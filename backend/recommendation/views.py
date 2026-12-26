"""Thin private HTTP adapters for Recommendation application services."""

import logging
import time

from rest_framework import serializers, status
from rest_framework.response import Response
from rest_framework.throttling import UserRateThrottle

from api.http import (
    PrivateAPIView,
    bounded_json_body,
    error_response,
    parse_product_id,
    validated_query,
    validation_error,
)
from news.application.story_read import StoryNotFound
from reading.application.reading_events import MAX_BODY_BYTES, EventBatchInvalid
from recommendation.application.dismissals import dismiss_story, undo_dismissal
from recommendation.application.for_you import for_you_page
from recommendation.application.for_you_cursor import InvalidCursor
from recommendation.application.preferences import (
    PersonalizationRefused,
    ReaderPreferences,
    reader_preferences,
    reset_recommendation,
    update_preferences,
)
from recommendation.application.reading_events import accept_reading_events, log_batch
from recommendation.serializers import (
    ForYouQuerySerializer,
    InvalidPreferences,
    parse_preferences,
    serialize_for_you_page,
    serialize_preferences,
)

logger = logging.getLogger("pulso.recommendation.controls")
for_you_logger = logging.getLogger("pulso.recommendation.for_you")

REFUSALS = {
    "notice_required": "Read the personalization notice first.",
    "personalization_paused": "Personalization is paused.",
}


def _refused(refusal: PersonalizationRefused) -> Response:
    return error_response(refusal.code, REFUSALS[refusal.code], status.HTTP_409_CONFLICT)


class ForYouView(PrivateAPIView):
    """GET only: it stores nothing. A failure to rank is a 5xx, never another order."""

    def get(self, request):
        started = time.monotonic()
        query, invalid = validated_query(request, ForYouQuerySerializer)
        if invalid:
            self._log(logging.INFO, "invalid", started)
            return invalid
        try:
            page = for_you_page(user=request.user, **query)
        except PersonalizationRefused as refusal:
            self._log(logging.INFO, refusal.code, started)
            return _refused(refusal)
        except InvalidCursor:
            self._log(logging.INFO, "invalid_cursor", started)
            return error_response(
                "invalid_cursor", "The cursor is invalid or expired.", status.HTTP_400_BAD_REQUEST
            )
        except Exception as error:
            # The type only: a message can carry IDs.
            self._log(logging.ERROR, "failed", started, exception_class=type(error).__name__)
            raise
        return Response(serialize_for_you_page(page))

    @staticmethod
    def _log(level: int, outcome: str, started: float, **facts) -> None:
        for_you_logger.log(
            level,
            "For you page not served",
            extra={
                "operation": "for_you_read",
                "outcome": outcome,
                "duration_ms": round((time.monotonic() - started) * 1000),
                **facts,
            },
        )


class ReadingEventThrottle(UserRateThrottle):
    """Advisory per-account batch rate; an operational bound, not fraud prevention."""

    scope = "reading_events"


class ReadingEventBatchView(PrivateAPIView):
    throttle_classes = [ReadingEventThrottle]
    # The body is size-checked before it is decoded, so DRF parsers are unused.
    parser_classes = []

    def post(self, request):
        started = time.monotonic()
        data, invalid = bounded_json_body(request, max_bytes=MAX_BODY_BYTES)
        if invalid:
            log_batch("invalid", started)
            return invalid
        try:
            outcomes = accept_reading_events(user=request.user, data=data, started=started)
        except EventBatchInvalid as error:
            return validation_error(error.fields)
        except PersonalizationRefused as refusal:
            return _refused(refusal)
        return Response(
            {
                "results": [
                    {"event_id": item.event_id, "outcome": item.outcome, "code": item.code}
                    for item in outcomes
                ]
            }
        )


class ControlWriteThrottle(UserRateThrottle):
    """Advisory per-account rate of control writes. Reads are not counted."""

    scope = "recommendation_writes"

    def allow_request(self, request, view):
        return request.method == "GET" or super().allow_request(request, view)


class ControlView(PrivateAPIView):
    """Logs one record for each request: operation, outcome and duration, never its content."""

    throttle_classes = [ControlWriteThrottle]
    # Bodies are size-checked before they are decoded, so DRF parsers are unused.
    parser_classes = []
    operations: dict[str, str] = {}

    def dispatch(self, request, *args, **kwargs):
        started = time.monotonic()
        response = super().dispatch(request, *args, **kwargs)
        if operation := self.operations.get(request.method):
            failed = response.status_code >= 400
            body = response.data if failed and isinstance(response.data, dict) else {}
            logger.info(
                "Recommendation control completed",
                extra={
                    "operation": operation,
                    "outcome": body.get("code", "failed") if failed else "success",
                    "duration_ms": round((time.monotonic() - started) * 1000),
                },
            )
        return response

    def initial(self, request, *args, **kwargs):
        super().initial(request, *args, **kwargs)
        if request.query_params:
            raise serializers.ValidationError(
                {name: ["Unknown field."] for name in sorted(request.query_params)}
            )

    def handle_exception(self, exc):
        if isinstance(exc, serializers.ValidationError):
            return validation_error(exc.detail)
        if isinstance(exc, StoryNotFound):
            return error_response(
                "story_not_found", "The Story was not found.", status.HTTP_404_NOT_FOUND
            )
        return super().handle_exception(exc)


def _require_empty_body(request) -> None:
    """Accept no body, or an empty JSON object."""

    raw = request.stream.read(16) if request.stream is not None else b""
    if raw.strip() not in (b"", b"{}"):
        raise serializers.ValidationError({"body": ["Expected an empty body."]})


def _story_id(value: str) -> int:
    if (parsed := parse_product_id(value)) is None:
        raise serializers.ValidationError({"story_id": ["Must be a positive decimal ID."]})
    return parsed


def _preferences(preferences: ReaderPreferences) -> Response:
    return Response(serialize_preferences(preferences))


class PreferencesView(ControlView):
    operations = {"GET": "preferences_read", "PATCH": "preferences_update"}

    def get(self, request):
        return _preferences(reader_preferences(request.user.pk))

    def patch(self, request):
        data, invalid = bounded_json_body(request)
        if invalid:
            return invalid
        try:
            changes = parse_preferences(data)
        except InvalidPreferences as error:
            return validation_error(error.fields)
        return _preferences(update_preferences(request.user.pk, **changes))


class ResetView(ControlView):
    operations = {"POST": "recommendation_reset"}

    def post(self, request):
        _require_empty_body(request)
        return _preferences(reset_recommendation(request.user.pk))


class DismissalView(ControlView):
    operations = {"PUT": "story_dismiss", "DELETE": "story_dismiss_undo"}

    def put(self, request, story_id: str):
        pk = _story_id(story_id)
        _require_empty_body(request)
        dismissed_at = dismiss_story(user_id=request.user.pk, story_id=pk)
        return Response(
            {
                "story_id": str(pk),
                "dismissed": True,
                "dismissed_at": serializers.DateTimeField().to_representation(dismissed_at),
            }
        )

    def delete(self, request, story_id: str):
        pk = _story_id(story_id)
        _require_empty_body(request)
        undo_dismissal(user_id=request.user.pk, story_id=pk)
        return Response(status=status.HTTP_204_NO_CONTENT)
