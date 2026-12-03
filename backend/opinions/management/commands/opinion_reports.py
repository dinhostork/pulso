"""Read an aggregated operator queue without exposing reporter identities."""

import json
from collections import defaultdict

from django.core.management.base import BaseCommand, CommandError
from django.core.serializers.json import DjangoJSONEncoder
from django.db.models import Case, Count, Max, Min, Q, Value, When
from django.db.models.functions import Coalesce

from opinions.models import ContentReport, Opinion, Reply, ReportState


class Command(BaseCommand):
    help = "List report counts per target. --show-content includes stored text on stdout."

    def add_arguments(self, parser):
        parser.add_argument("--state", choices=tuple(ReportState.values), default=ReportState.OPEN)
        parser.add_argument("--limit", type=int, default=25)
        parser.add_argument("--show-content", action="store_true")

    def handle(self, *args, **options):
        limit, show = options["limit"], options["show_content"]
        if not 1 <= limit <= 100:
            raise CommandError("--limit must be between 1 and 100 targets.")
        reports = ContentReport.objects.filter(state=options["state"])
        targets = list(
            reports.annotate(
                kind=Case(
                    When(opinion_id__isnull=False, then=Value("opinion")), default=Value("reply")
                ),
                target_id=Coalesce("opinion_id", "reply_id"),
                story_id=Coalesce("opinion__story_id", "reply__opinion__story_id"),
                target_state=Coalesce("opinion__state", "reply__state"),
            )
            .values("kind", "target_id", "story_id", "target_state")
            .annotate(first_reported=Min("created_at"), last_reported=Max("created_at"))
            .order_by("-last_reported", "kind", "target_id")[:limit]
        )
        if not targets:
            self.stdout.write("No matching report targets.")
            return
        opinion_ids = [row["target_id"] for row in targets if row["kind"] == "opinion"]
        reply_ids = [row["target_id"] for row in targets if row["kind"] == "reply"]
        selected = reports.filter(Q(opinion_id__in=opinion_ids) | Q(reply_id__in=reply_ids))
        reasons = defaultdict(dict)
        for oid, rid, reason, count in (
            selected.order_by()
            .values("opinion_id", "reply_id", "reason")
            .annotate(count=Count("pk"))
            .values_list("opinion_id", "reply_id", "reason", "count")
        ):
            reasons[_key(oid, rid)][reason] = count

        bodies = {}
        snapshots = defaultdict(list)
        if show:
            bodies = {
                "opinion": dict(
                    Opinion.objects.filter(pk__in=opinion_ids).values_list("pk", "body")
                ),
                "reply": dict(Reply.objects.filter(pk__in=reply_ids).values_list("pk", "body")),
            }
            for oid, rid, snapshot in (
                selected.exclude(body_snapshot="")
                .order_by("pk")
                .values_list("opinion_id", "reply_id", "body_snapshot")
            ):
                snapshots[_key(oid, rid)].append(snapshot)
        for row in targets:
            kind, target_id = row["kind"], row["target_id"]
            row["reason_counts"] = reasons[kind, target_id]
            if show:
                row["current_body"] = bodies[kind].get(target_id, "")
                row["snapshots"] = snapshots[kind, target_id]
            # No reporter/account/actor IDs, and never send this output to logs.
            self.stdout.write(json.dumps(row, cls=DjangoJSONEncoder, sort_keys=True))


def _key(opinion_id, reply_id):
    return ("opinion", opinion_id) if opinion_id is not None else ("reply", reply_id)
