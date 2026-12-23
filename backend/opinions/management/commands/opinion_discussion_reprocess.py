"""Re-embed one discussion after a model or parameter change (#97)."""

from django.conf import settings
from django.core.management.base import BaseCommand, CommandError

from opinions.application.discussion_operations import (
    DiscussionUnavailable,
    reprocess_discussion,
)
from semantic.providers import UnknownEmbeddingProvider

from ._operator import add_apply_options, resolve_apply, resolve_story


class Command(BaseCommand):
    help = (
        "Count a Story's embeddings for the configured model; specify --apply to delete "
        "them and mark the discussion STALE."
    )

    def add_arguments(self, parser):
        parser.add_argument("--story", required=True, help="Story id.")
        add_apply_options(parser)

    def handle(self, *args, **options):
        mode = resolve_apply(options)
        story_id = resolve_story(options["story"])
        try:
            plan = reprocess_discussion(story_id, apply=options["apply"])
        except DiscussionUnavailable:
            raise CommandError("The Story does not accept participation.") from None
        except UnknownEmbeddingProvider as exc:
            raise CommandError(str(exc)) from None
        self.stdout.write(
            f"{mode} story_id={story_id} model_key={plan.model_key} "
            f"embeddings={plan.embedding_count}"
        )
        if not options["apply"]:
            return
        if settings.OPINIONS_DISCUSSION_REFRESH_ENABLED:
            self.stdout.write("refresh=requested")
        else:
            self.stdout.write(
                "refresh=not_queued "
                f"next=opinion_discussion_refresh --story {story_id} --apply --actor STAFF_USERNAME"
            )
