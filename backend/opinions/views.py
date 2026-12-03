"""Thin private HTTP adapters for Opinion participation."""

import logging
from dataclasses import asdict
from time import monotonic
from uuid import UUID

from django.db import transaction
from rest_framework import serializers
from rest_framework.response import Response
from rest_framework.throttling import ScopedRateThrottle

from api.http import (
    PageQuerySerializer,
    PrivateAPIView,
    bounded_json_body,
    error_response,
    parse_product_id,
    validated_query,
    validation_error,
)
from news.application.story_cursors import CursorError
from news.application.story_read import StoryNotFound, StoryUnavailable, story_participation_state
from opinions.application.discussion_read import list_opinion_replies, list_story_opinions
from opinions.application.moderation import TargetKind, report_content
from opinions.application.participation import (
    ParticipationError,
    delete_opinion,
    edit_opinion,
    participation_for_viewer,
    publish_opinion,
)
from opinions.application.replies import create_reply, delete_reply, edit_reply
from opinions.application.representation import represent, unrepresent
from opinions.domain.lifecycle import ContentState, PositionValue
from opinions.domain.text import InvalidDiscussionText, normalize_discussion_text
from opinions.models import ReportReason
from opinions.serializers import opinion_projection, serialize_opinion, serialize_reply

logger = logging.getLogger("pulso.opinions.participation")

_ERRORS = {
    "invalid_cursor": (400, "The pagination cursor is invalid."),
    "story_not_found": (404, "This Story does not exist."),
    "story_unavailable": (410, "This Story is no longer available."),
    "opinion_not_found": (404, "This Opinion does not exist."),
    "reply_not_found": (404, "This Reply does not exist."),
    "reply_not_open": (409, "This Reply is not open for editing."),
    "opinion_exists": (409, "An Opinion already exists for this Story."),
    "content_not_open": (409, "This content is not open for reporting."),
    "own_content": (409, "You cannot report your own content."),
    "opinion_not_open": (409, "This Opinion is not open for editing."),
    "own_opinion": (409, "You cannot represent your own Opinion."),
    "representation_conflict": (409, "Representation changed. Try again."),
    "idempotency_conflict": (409, "The request ID is already in use."),
    "revision_conflict": (409, "The content changed. Reload and try again."),
    "display_name_required": (409, "Choose a display name first."),
    "forbidden": (403, "The action is forbidden."),
}


def _error(code):
    status, detail = _ERRORS[code]
    return error_response(code, detail, status)


def _body(request, required):
    payload, error = bounded_json_body(request)
    if error is not None:
        return None, error
    if payload.keys() != required:
        return None, validation_error(
            {"body": ["Expected exactly: " + ", ".join(sorted(required))]}
        )
    errors = {}
    try:
        payload["body"] = normalize_discussion_text(payload["body"])
    except InvalidDiscussionText as exc:
        errors["body"] = [str(exc)]
    if "position" in required:
        try:
            payload["position"] = PositionValue(payload["position"])
        except TypeError, ValueError:
            errors["position"] = ["Expected SUPPORT, OPPOSE, PARTIAL, or UNDECIDED."]
    if "client_request_id" in required:
        key = payload["client_request_id"]
        try:
            if not isinstance(key, str) or len(key) != 36:
                raise ValueError
            parsed = UUID(key)
            if str(parsed) != key.lower():
                raise ValueError
            payload["client_request_id"] = parsed
        except ValueError:
            errors["client_request_id"] = ["Expected a UUID with hyphens."]
    if "expected_revision" in required:
        revision = payload["expected_revision"]
        if type(revision) is not int or not 1 <= revision <= 2**31 - 1:
            errors["expected_revision"] = ["Expected a positive integer revision."]
    return (None, validation_error(errors)) if errors else (payload, None)


def _empty_body_error(request):
    if request.stream is None:
        return None
    raw = request.stream.read(16 * 1024 + 1)
    if len(raw) > 16 * 1024:
        return error_response("request_too_large", "The request body is too large.", 413)
    if raw:
        return validation_error({"body": ["Expected an empty body."]})
    return None


class DiscussionWriteThrottle(ScopedRateThrottle):
    def allow_request(self, request, view):
        return request.method not in {"POST", "PUT", "PATCH", "DELETE"} or super().allow_request(
            request, view
        )


class ParticipationView(PrivateAPIView):
    throttle_classes = [DiscussionWriteThrottle]
    throttle_scope = "opinion_writes"
    operations = {}

    def dispatch(self, request, *args, **kwargs):
        start = monotonic()
        response = super().dispatch(request, *args, **kwargs)
        operation = self.operations.get(request.method)
        if operation is not None:
            error = getattr(response, "data", None) or {}
            outcome = getattr(self, "outcome", None) or error.get("code", "ok")
            if outcome in {"validation_error", "request_too_large"}:
                outcome = "invalid"
            count = getattr(self, "result_count", None)
            metadata = {"count": count} if count is not None else {}
            logger.info(
                "opinion_participation",
                extra={
                    "operation": operation,
                    "outcome": outcome,
                    "duration_ms": round((monotonic() - start) * 1000),
                    **metadata,
                },
            )
        return response

    def handle_exception(self, exc):
        if isinstance(exc, (ParticipationError, StoryNotFound, StoryUnavailable)):
            return _error(exc.code)
        return super().handle_exception(exc)


class OpinionPageQuery(PageQuerySerializer):
    position = serializers.ChoiceField(choices=list(PositionValue), required=False)


def _discussion_query(request, serializer_class):
    repeated = {
        key: ["Parameter must not be repeated."]
        for key, values in request.query_params.lists()
        if len(values) > 1
    }
    if repeated:
        return None, validation_error(repeated)
    return validated_query(request, serializer_class)


class DiscussionReadView(ParticipationView):
    def handle_exception(self, exc):
        if isinstance(exc, CursorError):
            return _error("invalid_cursor")
        return super().handle_exception(exc)

    def page_response(self, page):
        self.outcome = "success"
        self.result_count = len(page.results)
        return Response(asdict(page))


class StoryOpinionsView(DiscussionReadView):
    operations = {"POST": "opinion_publish", "GET": "opinion_list_read"}

    def get(self, request, story_id):
        story_id = parse_product_id(story_id)
        if story_id is None:
            return _error("story_not_found")
        query, error = _discussion_query(request, OpinionPageQuery)
        if error is not None:
            return error
        return self.page_response(
            list_story_opinions(story_id=story_id, viewer_id=request.user.pk, **query)
        )

    def post(self, request, story_id):
        story_id = parse_product_id(story_id)
        if story_id is None:
            return _error("story_not_found")
        fields, error = _body(request, {"client_request_id", "position", "body"})
        if error is not None:
            return error
        with transaction.atomic():
            opinion, created = publish_opinion(
                author_id=request.user.pk,
                story_id=story_id,
                client_request_id=fields["client_request_id"],
                value=fields["position"],
                body=fields["body"],
            )
            data = serialize_opinion(
                opinion_projection(request.user.pk).get(pk=opinion.pk), request.user.pk
            )
        self.outcome = "created" if created else "replayed"
        return Response(data, status=201 if created else 200)


class StoryParticipationView(ParticipationView):
    operations = {"GET": "participation_read"}

    def get(self, request, story_id):
        story_id = parse_product_id(story_id)
        if story_id is None:
            return _error("story_not_found")
        return Response(participation_for_viewer(story_id=story_id, viewer=request.user))


class OpinionView(ParticipationView):
    operations = {"GET": "opinion_read", "PATCH": "opinion_edit", "DELETE": "opinion_delete"}

    def get(self, request, opinion_id):
        opinion_id = parse_product_id(opinion_id)
        with transaction.atomic():
            opinion = opinion_projection(request.user.pk).filter(pk=opinion_id).first()
            if opinion is None:
                return _error("opinion_not_found")
            if story_participation_state(opinion.story_id) != "AVAILABLE":
                return _error("story_unavailable")
            if opinion.state != ContentState.PUBLISHED and not opinion.published_reply_count:
                return _error("opinion_not_found")
            return Response(serialize_opinion(opinion, request.user.pk))

    def patch(self, request, opinion_id):
        opinion_id = parse_product_id(opinion_id)
        if opinion_id is None:
            return _error("opinion_not_found")
        fields, error = _body(request, {"position", "body", "expected_revision"})
        if error is not None:
            return error
        with transaction.atomic():
            opinion, changed = edit_opinion(
                author_id=request.user.pk,
                opinion_id=opinion_id,
                value=fields["position"],
                body=fields["body"],
                expected_revision=fields["expected_revision"],
            )
            data = serialize_opinion(
                opinion_projection(request.user.pk).get(pk=opinion.pk), request.user.pk
            )
        self.outcome = "updated" if changed else "unchanged"
        return Response(data)

    def delete(self, request, opinion_id):
        opinion_id = parse_product_id(opinion_id)
        if opinion_id is None:
            return _error("opinion_not_found")
        if (error := _empty_body_error(request)) is not None:
            return error
        changed = delete_opinion(author_id=request.user.pk, opinion_id=opinion_id)
        self.outcome = "deleted" if changed else "absent"
        return Response(status=204)


class OpinionRepliesView(DiscussionReadView):
    operations = {"GET": "reply_list_read", "POST": "reply_create"}
    throttle_scope = "reply_writes"

    def get(self, request, opinion_id):
        opinion_id = parse_product_id(opinion_id)
        if opinion_id is None:
            return _error("opinion_not_found")
        query, error = _discussion_query(request, PageQuerySerializer)
        if error is not None:
            return error
        return self.page_response(
            list_opinion_replies(opinion_id=opinion_id, viewer_id=request.user.pk, **query)
        )

    def post(self, request, opinion_id):
        opinion_id = parse_product_id(opinion_id)
        if opinion_id is None:
            return _error("opinion_not_found")
        fields, error = _body(request, {"client_request_id", "body"})
        if error is not None:
            return error
        with transaction.atomic():
            reply, created = create_reply(
                opinion_id=opinion_id,
                author_id=request.user.pk,
                client_request_id=fields["client_request_id"],
                body=fields["body"],
            )
            data = serialize_reply(reply, request.user.pk, reported=False)
        self.outcome = "created" if created else "replayed"
        return Response(data, status=201 if created else 200)


class ReplyView(ParticipationView):
    operations = {"PATCH": "reply_edit", "DELETE": "reply_delete"}
    throttle_scope = "reply_writes"

    def patch(self, request, reply_id):
        reply_id = parse_product_id(reply_id)
        if reply_id is None:
            return _error("reply_not_found")
        fields, error = _body(request, {"body", "expected_revision"})
        if error is not None:
            return error
        with transaction.atomic():
            reply, changed = edit_reply(
                reply_id=reply_id,
                author_id=request.user.pk,
                body=fields["body"],
                expected_revision=fields["expected_revision"],
            )
            data = serialize_reply(reply, request.user.pk, reported=False)
        self.outcome = "updated" if changed else "unchanged"
        return Response(data)

    def delete(self, request, reply_id):
        reply_id = parse_product_id(reply_id)
        if reply_id is None:
            return _error("reply_not_found")
        if (error := _empty_body_error(request)) is not None:
            return error
        self.outcome = (
            "deleted" if delete_reply(reply_id=reply_id, author_id=request.user.pk) else "absent"
        )
        return Response(status=204)


class RepresentationView(ParticipationView):
    operations = {"PUT": "represents_me_set", "DELETE": "represents_me_clear"}
    throttle_scope = "represents_me_writes"

    @staticmethod
    def _response(result):
        return Response(
            {
                "opinion_id": str(result.opinion_id),
                "represents_me": result.represents_me,
                "represents_count": result.represents_count,
            }
        )

    def put(self, request, opinion_id):
        opinion_id = parse_product_id(opinion_id)
        if opinion_id is None:
            return _error("opinion_not_found")
        payload, error = bounded_json_body(request)
        if error is not None:
            return error
        if payload:
            return validation_error({"body": ["Expected an empty JSON object."]})
        result = represent(opinion_id=opinion_id, viewer_id=request.user.pk)
        self.outcome = "set" if result.changed else "existing"
        return self._response(result)

    def delete(self, request, opinion_id):
        opinion_id = parse_product_id(opinion_id)
        if opinion_id is None:
            return _error("opinion_not_found")
        if (error := _empty_body_error(request)) is not None:
            return error
        result = unrepresent(opinion_id=opinion_id, viewer_id=request.user.pk)
        self.outcome = "cleared" if result.changed else "absent"
        return self._response(result)


class ReportContentView(ParticipationView):
    operations = {"PUT": "content_report"}
    throttle_scope = "content_reports"
    kind: TargetKind = "opinion"

    def put(self, request, target_id):
        target_id = parse_product_id(target_id)
        if target_id is None:
            return _error(f"{self.kind}_not_found")
        payload, error = bounded_json_body(request)
        if error is not None:
            return error
        if payload.keys() != {"reason"}:
            return validation_error({"body": ["Expected exactly: reason"]})
        try:
            reason = ReportReason(payload["reason"])
        except TypeError, ValueError:
            return validation_error({"reason": ["Expected one of the supported report reasons."]})
        result = report_content(
            kind=self.kind, target_id=target_id, reporter_id=request.user.pk, reason=reason
        )
        self.outcome = result.outcome
        return Response(
            {
                "target": {"kind": self.kind, "id": str(target_id)},
                "reported": True,
                "reason": result.reason,
            }
        )
