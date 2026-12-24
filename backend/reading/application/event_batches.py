"""Shared rules of client-reported event batches: FeedImpression and ReadingEvent.

Reports are client claims. Validation proves only their shape and bounds, and
runs before any write; acceptance stores each new report once and never changes
a stored one.
"""

import re
import time
import uuid
from collections.abc import Callable, Collection, Mapping, Sequence
from dataclasses import dataclass, field
from datetime import datetime, timedelta

from django.db import IntegrityError, transaction
from django.utils.dateparse import parse_datetime

# Validated v1 policy; see docs/architecture/mobile-feed.md "FeedImpression
# server policy" for the evidence and the #51 client queue it is sized against.
MAX_BODY_BYTES = 32 * 1024
MAX_BATCH_EVENTS = 20
MAX_EVENT_AGE = timedelta(hours=24)
MAX_CLOCK_AHEAD = timedelta(minutes=5)
POLICY_VERSION = 1
MAX_PRUNE_BATCH = 10_000

_MAX_ID = 2**63 - 1
_DECIMAL_ID = re.compile(r"[1-9][0-9]{0,18}")
_UUID = re.compile(r"[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}")
_MAX_TIMESTAMP_CHARS = 40


class EventBatchInvalid(ValueError):
    """The whole batch failed structural validation; nothing was written."""

    def __init__(self, fields: dict[str, list[str]]):
        super().__init__("invalid event batch")
        self.fields = fields


@dataclass(frozen=True)
class ReportedEvent:
    """One valid report. `reported` holds the columns that identify a replay."""

    wire_event_id: str
    event_id: uuid.UUID
    reported: Mapping[str, object]
    #: Columns written with the row but not compared, because they may change later.
    derived: Mapping[str, object] = field(default_factory=dict)


@dataclass(frozen=True)
class EventOutcome:
    event_id: str
    outcome: str
    code: str | None


@dataclass(frozen=True)
class PruneResult:
    cutoff: datetime
    eligible: int
    deleted: int
    batches: int
    applied: bool


def strict_int(value) -> int | None:
    return value if isinstance(value, int) and not isinstance(value, bool) else None


class EventReader:
    """Reads the fields of one event and collects an error for each invalid one."""

    def __init__(self, index: int, value: dict, *, now: datetime, errors: dict):
        self._prefix = f"events[{index}]"
        self._value = value
        self._now = now
        self._errors = errors

    def fail(self, name: str, message: str) -> None:
        self._errors[f"{self._prefix}.{name}"] = [message]

    def uuid(self, name: str) -> uuid.UUID | None:
        value = self._value[name]
        if isinstance(value, str) and _UUID.fullmatch(value):
            return uuid.UUID(value)
        self.fail(name, "Must be a UUID string.")
        return None

    def product_id(self, name: str) -> int | None:
        value = self._value[name]
        if isinstance(value, str) and _DECIMAL_ID.fullmatch(value) and int(value) <= _MAX_ID:
            return int(value)
        self.fail(name, "Must be a positive decimal ID string.")
        return None

    def policy_version(self) -> int:
        if strict_int(self._value["policy_version"]) != POLICY_VERSION:
            self.fail("policy_version", f"Must be {POLICY_VERSION}.")
        return POLICY_VERSION

    def occurred_at(self) -> datetime | None:
        raw, parsed = self._value["occurred_at"], None
        if isinstance(raw, str) and len(raw) <= _MAX_TIMESTAMP_CHARS:
            try:
                parsed = parse_datetime(raw)
            except ValueError:
                parsed = None
        if parsed is None or parsed.tzinfo is None:
            self.fail("occurred_at", "Must be an ISO-8601 timestamp with a time zone.")
            return None
        if not self._now - MAX_EVENT_AGE <= parsed <= self._now + MAX_CLOCK_AHEAD:
            self.fail(
                "occurred_at",
                "Must be at most 24 hours old and at most 5 minutes ahead of the server.",
            )
            return None
        return parsed


def validate_batch(
    data,
    *,
    now: datetime,
    fields: frozenset[str],
    read: Callable[[EventReader, dict], ReportedEvent],
) -> tuple[ReportedEvent, ...]:
    """Validate the whole request body before any write; all or nothing.

    Each event must have exactly `fields`; `read` then checks their values.
    """

    if not isinstance(data, dict):
        raise EventBatchInvalid({"body": ["Expected an object."]})
    unknown = sorted(set(data) - {"events"}, key=str)
    if unknown:
        raise EventBatchInvalid({str(name): ["Unknown field."] for name in unknown})
    events = data.get("events")
    if not isinstance(events, list):
        raise EventBatchInvalid({"events": ["Expected a list."]})
    if not 1 <= len(events) <= MAX_BATCH_EVENTS:
        raise EventBatchInvalid(
            {"events": [f"Must contain between 1 and {MAX_BATCH_EVENTS} events."]}
        )
    errors: dict[str, list[str]] = {}
    parsed = []
    for index, value in enumerate(events):
        if not isinstance(value, dict):
            errors[f"events[{index}]"] = ["Expected an object."]
            continue
        reader = EventReader(index, value, now=now, errors=errors)
        for name in sorted(set(value) - fields, key=str):
            reader.fail(name, "Unknown field.")
        for name in sorted(fields - set(value)):
            reader.fail(name, "This field is required.")
        if set(value) == fields:
            parsed.append(read(reader, value))
    if errors:
        raise EventBatchInvalid(errors)
    return tuple(parsed)


def _replayed(row, event: ReportedEvent) -> EventOutcome:
    if all(getattr(row, name) == value for name, value in event.reported.items()):
        return EventOutcome(event.wire_event_id, "duplicate", None)
    return EventOutcome(event.wire_event_id, "rejected", "event_conflict")


def _violated_constraint(error: IntegrityError) -> str | None:
    diagnostic = getattr(error.__cause__, "diag", None)
    return getattr(diagnostic, "constraint_name", None)


@transaction.atomic
def store_events(
    model,
    *,
    user,
    events: Sequence[ReportedEvent],
    received_at: datetime,
    unique_constraints: Collection[str],
    missing: Callable[[ReportedEvent], str | None],
) -> tuple[EventOutcome, ...]:
    """Store each new report once, in input order; `missing` names an unknown reference."""

    seen = {
        row.event_id: row
        for row in model.objects.filter(
            user=user, event_id__in={event.event_id for event in events}
        )
    }

    def accept(event: ReportedEvent) -> EventOutcome:
        if (existing := seen.get(event.event_id)) is not None:
            return _replayed(existing, event)
        if code := missing(event):
            return EventOutcome(event.wire_event_id, "rejected", code)
        try:
            # The savepoint keeps one expected unique violation from aborting the
            # enclosing batch transaction.
            with transaction.atomic():
                row = model.objects.create(
                    user=user,
                    event_id=event.event_id,
                    received_at=received_at,
                    **event.reported,
                    **event.derived,
                )
        except IntegrityError as error:
            if _violated_constraint(error) not in unique_constraints:
                raise
            # A parallel delivery committed first. The first persisted report wins.
            winner = model.objects.filter(user=user, event_id=event.event_id).first()
            if winner is None:
                return EventOutcome(event.wire_event_id, "rejected", "event_conflict")
            seen[event.event_id] = winner
            return _replayed(winner, event)
        seen[event.event_id] = row
        return EventOutcome(event.wire_event_id, "accepted", None)

    return tuple(accept(event) for event in events)


def outcome_counts(outcomes: Sequence[EventOutcome]) -> dict[str, int]:
    """Bounded log counts; `rejected_count` holds the unknown references."""

    conflicts = sum(item.code == "event_conflict" for item in outcomes)
    return {
        "count": len(outcomes),
        "accepted_count": sum(item.outcome == "accepted" for item in outcomes),
        "duplicate_count": sum(item.outcome == "duplicate" for item in outcomes),
        "conflict_count": conflicts,
        "rejected_count": sum(item.outcome == "rejected" for item in outcomes) - conflicts,
    }


def cutoff_before(now: datetime, days: int) -> datetime:
    """The receipt time before which rows are past a retention of `days`."""

    if days < 1:
        raise ValueError("Retention must be at least one day")
    return now - timedelta(days=days)


def prune_received_before(
    model,
    *,
    cutoff: datetime,
    batch_size: int,
    max_batches: int | None,
    apply: bool,
    logger,
    message: str,
    operation: str,
) -> PruneResult:
    """Count, and with `apply` delete, rows received before one fixed cutoff.

    Each batch deletes at most `batch_size` rows in its own short transaction,
    oldest first, so re-running with the same cutoff resumes where it stopped.
    """

    if not 1 <= batch_size <= MAX_PRUNE_BATCH:
        raise ValueError(f"batch_size must be between 1 and {MAX_PRUNE_BATCH}")
    if max_batches is not None and max_batches < 1:
        raise ValueError("max_batches must be positive")
    started = time.monotonic()
    eligible_rows = model.objects.filter(received_at__lt=cutoff)
    eligible = eligible_rows.count()
    deleted = 0
    batches = 0
    while apply and (max_batches is None or batches < max_batches):
        ids = list(
            eligible_rows.order_by("received_at", "pk").values_list("pk", flat=True)[:batch_size]
        )
        if not ids:
            break
        with transaction.atomic():
            count, _ = model.objects.filter(pk__in=ids, received_at__lt=cutoff).delete()
        deleted += count
        batches += 1
        if len(ids) < batch_size:
            break
    logger.info(
        message,
        extra={
            "operation": operation,
            "outcome": "applied" if apply else "dry_run",
            "eligible_count": eligible,
            "deleted": deleted,
            "batch_count": batches,
            "cutoff": cutoff.isoformat(),
            "duration_ms": round((time.monotonic() - started) * 1000),
        },
    )
    return PruneResult(cutoff, eligible, deleted, batches, apply)
