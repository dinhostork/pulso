"""JSON-lines formatting for the `pulso` logger tree (issue #20).

Standard library only: no logging dependency is introduced, and a future log
shipper needs no change because every record is one JSON object on one line.

The formatter never serializes `record.__dict__` wholesale. Only the fields in
`SAFE_FIELDS` below are emitted, so an accidental
`extra={"payload": ...}` at some future call site cannot leak publication
content, headers, credentials or adapter configuration into the logs. Adding a
field to that tuple is a deliberate decision; logs are operational metadata,
never a copy of article content.
"""

import json
import logging
import re
from datetime import UTC, datetime

#: Operational identifiers, statuses and counts that may be emitted. Content
#: fields (title, description, body_text, summary_html, content_html, payload,
#: adapter_config, headers, credentials) and Story-derived content (synthesis
#: text, prompts, provider responses, vectors) are deliberately absent and must
#: never be added.
SAFE_FIELDS = (
    # Stable ingestion context (news/logging.py).
    "source_id",
    "source_slug",
    "endpoint_id",
    "adapter",
    "run_id",
    "task_id",
    "attempt",
    "trigger",
    # Per-item provenance and result.
    "raw_article_id",
    "position",
    "external_key",
    "external_key_kind",
    "truncated",
    "state",
    "outcome",
    "operation",
    "count",
    "rejection_reason",
    "article_id",
    # Run result.
    "status",
    "error_kind",
    "http_status",
    "duration_ms",
    "will_retry",
    "retry_after",
    # Run counters, mirroring IngestionRun.
    "items_received",
    "items_rejected",
    "raw_created",
    "raw_changed",
    "raw_unchanged",
    "items_processed",
    "items_failed",
    "identity_duplicates",
    "content_duplicates",
    "raw_rejected",
    "source_identity_conflicts",
    # Task orchestration.
    "countdown",
    "dispatched",
    "skipped_not_due",
    "skipped_running",
    "skipped_inactive",
    "limit",
    "overflow",
    "exception_class",
    # Identity conflicts (identifiers only).
    "canonical_url",
    "external_id_article_id",
    "canonical_url_article_id",
    "incoming_source_slug",
    "existing_source_slug",
    "incoming_endpoint_id",
    "existing_endpoint_id",
    # Story processing (#29): identifiers, versions and states only.
    "story_id",
    "pipeline_key",
    "attempts",
    # Story enrichment (#30): counts and extractor identity only.
    "topic_count",
    "entity_count",
    "model_key",
    # Story synthesis (#31): counts only.
    "input_article_count",
    "element_count",
    # Story observability (#33): step names, decisions, numbers and states.
    # `story_id`, `model_key`, `topic_count`, `entity_count`, `error_kind`,
    # `duration_ms`, `outcome` and `state` are already listed above.
    "step",
    "failed_step",
    "candidate_count",
    "chosen_story_id",
    "distance",
    "threshold",
    "decision",
    "match_reason",
    "match_rule",
    "matcher_key",
    "member_count",
    "article_count",
    "source_count",
    "synthesis_source_count",
    "refresh_state",
    "refresh_reason",
    # Reading FeedImpression batches and retention (#43): counts only, never
    # event, session or Story identifiers.
    "accepted_count",
    "duplicate_count",
    "conflict_count",
    "rejected_count",
    "eligible_count",
    "batch_count",
    # Account deletion (#64): aggregate counts, never account identifiers.
    "opinions_count",
    "replies_count",
    "positions_count",
    "representations_count",
    "reports_filed_count",
    "bookmarks_count",
    "impressions_count",
    "recommendation_preferences_count",
    "interest_areas_count",
    "story_dismissals_count",
    "interest_profiles_count",
    "interest_profile_entries_count",
    # Discussion refresh (#94): counts and configuration keys, never identifiers.
    "clustering_key",
    "embedded_count",
    "group_count",
    "unassigned_count",
    "unlabelled_count",
    "relation_count",
    # Interest profile sweep (#138): counts, never accounts, Stories or areas.
    "rebuilt_count",
    "unchanged_count",
    "superseded_count",
    "inactive_count",
    "failed_count",
    "overdue_count",
    "profiles_deleted",
    "dismissals_deleted",
    # For you (#140): the ranker, versions and counts, never a reader, Story, area or reason.
    "ranker",
    "fallback_reason",
    "ranking_key",
    "personalized",
    "profile_stored",
    "affinity_count",
    "recent_count",
    "exploration_count",
    "affinity_shortfall",
    "exploration_shortfall",
    # Retention.
    "deleted",
    "retention_days",
    "cutoff",
)

#: Bound for any single string value, so one record can never grow unbounded.
MAX_VALUE_CHARS = 512

_MISSING = object()


def _jsonable(value: object) -> object:
    """Keep primitives; describe anything else by type instead of by content."""

    if value is None or isinstance(value, bool | int | float):
        return value
    if isinstance(value, str):
        # str() normalizes str subclasses such as Django's TextChoices members.
        return str(value)[:MAX_VALUE_CHARS]
    return type(value).__name__


_FOR_YOU_QUERY = re.compile(r"(/api/feed/for-you/?)\?\S*")


class ForYouQueryFilter(logging.Filter):
    """Cut the query string of `/api/feed/for-you` out of request lines (#142).

    The cursor holds a reader's order and reasons, and it is signed, not
    encrypted (ADR-0020). Django's development server logs whole request lines;
    another server or a proxy needs the same rule in its own configuration.
    """

    def filter(self, record: logging.LogRecord) -> bool:
        if isinstance(record.args, tuple):
            record.args = tuple(
                _FOR_YOU_QUERY.sub(r"\1", value) if isinstance(value, str) else value
                for value in record.args
            )
        return True


class JsonLinesFormatter(logging.Formatter):
    """Render one log record as a single-line JSON object."""

    def format(self, record: logging.LogRecord) -> str:
        payload = {
            "timestamp": datetime.fromtimestamp(record.created, tz=UTC).isoformat(),
            "level": record.levelname,
            "logger": record.name,
            # getMessage() keeps existing %-parameterized messages working.
            "message": record.getMessage()[:MAX_VALUE_CHARS],
        }
        for field in SAFE_FIELDS:
            value = getattr(record, field, _MISSING)
            if value is not _MISSING:
                payload[field] = _jsonable(value)
        if record.exc_info and record.exc_info[0] is not None:
            # The class only: exception arguments and tracebacks may carry
            # transport data or secrets, and Celery/Django keep their own
            # traceback output on their own loggers.
            payload.setdefault("exception_class", record.exc_info[0].__name__)
        return json.dumps(payload, ensure_ascii=False, separators=(",", ":"))
