"""Refresh one discussion or a bounded set of stale or failed ones (#97)."""

from django.core.management.base import BaseCommand, CommandError

from opinions.application.discussion_operations import (
    DispatchFailed,
    dispatch_refreshes,
    preview_refresh,
    refresh_targets,
    run_refreshes,
)
from opinions.application.discussion_reconcile import failed_discussions, stale_discussions
from opinions.application.discussion_refresh import RefreshOutcome
from semantic.providers import UnknownEmbeddingProvider

from ._operator import add_apply_options, resolve_apply, resolve_story, shown

_FAILED = (RefreshOutcome.PROVIDER_FAILED, RefreshOutcome.REFRESH_FAILED)


class Command(BaseCommand):
    help = "List the discussions a refresh would cover; specify --apply to refresh them."

    def add_arguments(self, parser):
        target = parser.add_mutually_exclusive_group(required=True)
        target.add_argument("--story", help="Story id.")
        target.add_argument(
            "--stale",
            action="store_true",
            help="STALE discussions, and those never marked or built with other settings.",
        )
        target.add_argument("--failed", action="store_true", help="FAILED discussions.")
        parser.add_argument("--limit", type=int, default=100, help="At most 1000 discussions.")
        parser.add_argument(
            "--sync", action="store_true", help="Refresh in this process instead of a worker."
        )
        add_apply_options(parser)

    def handle(self, *args, **options):
        if not 1 <= options["limit"] <= 1000:
            raise CommandError("--limit must be between 1 and 1000.")
        mode = resolve_apply(options)
        story_ids = self._select(options)
        self.stdout.write(f"{mode} selected={len(story_ids)}")
        if not options["apply"]:
            for target in refresh_targets(story_ids):
                self.stdout.write(
                    f"story_id={target.story_id} "
                    f"refresh_state={target.refresh_state or 'MISSING'} "
                    f"attempts={target.attempts} refresh_error={shown(target.refresh_error)}"
                )
            preview_refresh(len(story_ids))
        elif options["sync"]:
            self._run(story_ids)
        else:
            self._dispatch(story_ids)

    @staticmethod
    def _select(options) -> list[int]:
        if options["story"] is not None:
            return [resolve_story(options["story"])]
        select = failed_discussions if options["failed"] else stale_discussions
        try:
            return select(options["limit"])
        except UnknownEmbeddingProvider as exc:
            raise CommandError(str(exc)) from None

    def _run(self, story_ids):
        failures = 0
        for story_id, result in run_refreshes(story_ids):
            failures += result.outcome in _FAILED
            self.stdout.write(
                f"story_id={story_id} outcome={result.outcome} eligible={result.eligible_count} "
                f"embedded={result.embedded_count} groups={result.group_count} "
                f"unassigned={result.unassigned_count} error_kind={shown(result.error_kind)}"
            )
        if failures:
            raise CommandError(f"{failures} of {len(story_ids)} refreshes failed.")

    def _dispatch(self, story_ids):
        try:
            for story_id in dispatch_refreshes(story_ids):
                self.stdout.write(f"story_id={story_id} outcome=queued")
        except DispatchFailed as exc:
            raise CommandError(f"The broker refused a refresh: {exc}.") from None
