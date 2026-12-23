"""Thin private HTTP adapters for the Opinion Engine reads (#87, #98)."""

import logging
from dataclasses import asdict
from time import monotonic

from rest_framework.response import Response

from api.http import PageQuerySerializer, PrivateAPIView, error_response, parse_product_id
from news.application.story_cursors import CursorError
from news.application.story_read import StoryNotFound, StoryUnavailable
from opinions.application.perspective_read import (
    PerspectiveError,
    list_perspective_opinions,
    perspective_for_viewer,
)
from opinions.application.pulse import pulse_for_viewer

from .views import _discussion_query

logger = logging.getLogger("pulso.opinions.engine")

_ERRORS = {
    "invalid_cursor": (400, "The pagination cursor is invalid."),
    "perspective_not_found": (404, "This Perspective does not exist."),
    "perspective_changed": (404, "This Perspective changed as new Opinions arrived."),
    "generation_changed": (409, "The Perspectives were updated. Reload the list."),
    "story_not_found": (404, "This Story does not exist."),
    "story_unavailable": (410, "This Story is no longer available."),
}


def _error(code):
    status, message = _ERRORS[code]
    return error_response(code, message, status)


class EngineReadView(PrivateAPIView):
    """Logs one `pulso.opinions.engine` record per request: operation, outcome, duration."""

    operation = ""

    def dispatch(self, request, *args, **kwargs):
        start = monotonic()
        response = super().dispatch(request, *args, **kwargs)
        error = getattr(response, "data", None) or {}
        outcome = error.get("code", "ok") if response.status_code >= 400 else "ok"
        logger.info(
            "opinion_engine_read",
            extra={
                "operation": self.operation,
                "outcome": outcome,
                "duration_ms": round((monotonic() - start) * 1000),
            },
        )
        return response

    def handle_exception(self, exc):
        if isinstance(exc, StoryNotFound):
            return _error("story_not_found")
        if isinstance(exc, StoryUnavailable):
            return _error("story_unavailable")
        if isinstance(exc, PerspectiveError):
            return _error(exc.code)
        if isinstance(exc, CursorError):
            return _error("invalid_cursor")
        return super().handle_exception(exc)


class StoryPulseView(EngineReadView):
    operation = "pulse_read"

    def get(self, request, story_id):
        story_id = parse_product_id(story_id)
        if story_id is None:
            return _error("story_not_found")
        return Response(pulse_for_viewer(story_id=story_id, viewer_id=request.user.pk))


class PerspectiveView(EngineReadView):
    operation = "perspective_read"

    def get(self, request, perspective_id):
        perspective_id = parse_product_id(perspective_id)
        if perspective_id is None:
            return _error("perspective_not_found")
        return Response(
            perspective_for_viewer(perspective_id=perspective_id, viewer_id=request.user.pk)
        )


class PerspectiveOpinionsView(EngineReadView):
    operation = "perspective_members_read"

    def get(self, request, perspective_id):
        perspective_id = parse_product_id(perspective_id)
        if perspective_id is None:
            return _error("perspective_not_found")
        query, error = _discussion_query(request, PageQuerySerializer)
        if error is not None:
            return error
        page = list_perspective_opinions(
            perspective_id=perspective_id, viewer_id=request.user.pk, **query
        )
        return Response(asdict(page))
