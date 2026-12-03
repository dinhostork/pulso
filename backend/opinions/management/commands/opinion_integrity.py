"""Read-only consistency audit for Opinion Core participation."""

from django.core.management.base import BaseCommand, CommandError
from django.db.models import Exists, OuterRef, Q

from news.models import Story
from opinions.domain.lifecycle import ContentState, PositionState
from opinions.models import ContentReport, Opinion, Position, ReportState


class Command(BaseCommand):
    help = "Audit Opinion and Position consistency without writing to the database."

    def handle(self, *args, **options):
        authored = Opinion.objects.filter(
            story_id=OuterRef("story_id"), author_id=OuterRef("user_id")
        )
        position = Position.objects.filter(
            story_id=OuterRef("story_id"),
            user_id=OuterRef("author_id"),
            value=OuterRef("position"),
        )
        archived = Story.objects.filter(
            Q(Exists(Position.objects.filter(story_id=OuterRef("pk"))))
            | Q(Exists(Opinion.objects.filter(story_id=OuterRef("pk")))),
            status=Story.Status.ARCHIVED,
        ).count()
        checks = {
            "active_without_published": Position.objects.filter(state=PositionState.ACTIVE)
            .filter(~Exists(authored.filter(state=ContentState.PUBLISHED)))
            .count(),
            "published_without_matching_active": Opinion.objects.filter(
                state=ContentState.PUBLISHED
            )
            .filter(~Exists(position.filter(state=PositionState.ACTIVE)))
            .count(),
            "suspended_without_removed": Position.objects.filter(state=PositionState.SUSPENDED)
            .filter(~Exists(authored.filter(state=ContentState.REMOVED)))
            .count(),
            "removed_without_matching_suspended": Opinion.objects.filter(state=ContentState.REMOVED)
            .filter(~Exists(position.filter(state=PositionState.SUSPENDED)))
            .count(),
            "open_report_empty_snapshot": ContentReport.objects.filter(
                state=ReportState.OPEN, body_snapshot=""
            ).count(),
            "resolved_report_with_snapshot": ContentReport.objects.filter(
                state=ReportState.RESOLVED
            )
            .exclude(body_snapshot="")
            .count(),
        }
        for name, count in {**checks, "archived_with_participation": archived}.items():
            self.stdout.write(f"{name}={count}")
        if any(checks.values()):
            raise CommandError("Opinion participation integrity check failed.")
