"""Thin private HTTP adapters for Recommendation application services."""

import time

from rest_framework import status
from rest_framework.response import Response
from rest_framework.throttling import UserRateThrottle

from api.http import PrivateAPIView, bounded_json_body, error_response, validation_error
from reading.application.reading_events import MAX_BODY_BYTES, EventBatchInvalid
from recommendation.application.preferences import PersonalizationRefused
from recommendation.application.reading_events import accept_reading_events, log_batch

REFUSALS = {
    "notice_required": "Read the personalization notice first.",
    "personalization_paused": "Personalization is paused.",
}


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
            return error_response(refusal.code, REFUSALS[refusal.code], status.HTTP_409_CONFLICT)
        return Response(
            {
                "results": [
                    {"event_id": item.event_id, "outcome": item.outcome, "code": item.code}
                    for item in outcomes
                ]
            }
        )
