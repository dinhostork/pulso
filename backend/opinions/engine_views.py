"""Thin private HTTP adapters for the Opinion Engine reads (#87)."""

import logging
from time import monotonic

from rest_framework.response import Response

from api.http import PrivateAPIView, error_response, parse_product_id
from news.application.story_read import StoryNotFound, StoryUnavailable
from opinions.application.pulse import pulse_for_viewer

logger = logging.getLogger("pulso.opinions.engine")

_ERRORS = {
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
        return super().handle_exception(exc)


class StoryPulseView(EngineReadView):
    operation = "pulse_read"

    def get(self, request, story_id):
        story_id = parse_product_id(story_id)
        if story_id is None:
            return _error("story_not_found")
        return Response(pulse_for_viewer(story_id=story_id, viewer_id=request.user.pk))
