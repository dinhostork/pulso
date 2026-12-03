"""Seed one fictional discussion through normal Opinion Core application services."""

from uuid import NAMESPACE_URL, uuid5

from django.contrib.auth import get_user_model
from django.core.management.base import BaseCommand, CommandError
from django.db import transaction

from news.models import Story
from opinions.application.participation import ParticipationError, publish_opinion
from opinions.application.replies import create_reply
from opinions.application.representation import represent
from opinions.domain.lifecycle import PositionValue
from opinions.models import Opinion, Reply

AUTHORS = (
    ("pulso-fictional-lantern", "Fictional Lantern"),
    ("pulso-fictional-kestrel", "Fictional Kestrel"),
)


class Command(BaseCommand):
    help = "Preview fictional discussion on a demo Story only. Use --apply to write."

    def add_arguments(self, parser):
        parser.add_argument("--story", type=int, required=True)
        parser.add_argument("--apply", action="store_true")

    @transaction.atomic
    def handle(self, *args, **options):
        story = Story.objects.filter(pk=options["story"], status=Story.Status.ACTIVE).first()
        if story is None:
            raise CommandError("Choose an active fictional Story.")
        members = story.story_articles.filter(is_primary=True)
        if (
            not members.exists()
            or members.exclude(article__source__slug__startswith="fictional-").exists()
        ):
            raise CommandError("Choose a Story containing only fictional demo Articles.")
        self.stdout.write(
            f"Fictional demonstration for Story {story.pk}: one Opinion, one reply, one mark."
        )
        if not options["apply"]:
            self.stdout.write("Dry run: nothing was written.")
            return
        accounts = []
        for username, name in AUTHORS:
            model = get_user_model()
            user = model.objects.filter(username=username).first()
            if user is None:
                user = model.objects.create_user(username=username, display_name=name)
            if (
                user.has_usable_password()
                or user.display_name != name
                or user.is_staff
                or user.is_superuser
            ):
                raise CommandError("A fictional demo account conflicts with an existing account.")
            accounts.append(user)
        lantern, kestrel = accounts
        opinion_key = uuid5(NAMESPACE_URL, f"pulso:fictional-discussion:{story.pk}:opinion")
        reply_key = uuid5(NAMESPACE_URL, f"pulso:fictional-discussion:{story.pk}:reply")
        prior = Opinion.objects.filter(author=lantern, client_request_id=opinion_key).first()
        if prior is not None:
            if Reply.objects.filter(
                author=kestrel, client_request_id=reply_key, opinion=prior
            ).exists():
                self.stdout.write("Already seeded; existing content was not changed.")
                return
            raise CommandError("A partial demo exists; use a new fictional Story.")
        try:
            opinion, _ = publish_opinion(
                author_id=lantern.pk,
                story_id=story.pk,
                client_request_id=opinion_key,
                value=PositionValue.SUPPORT,
                body="Add a covered waiting area to the fictional harbor.",
            )
            create_reply(
                opinion_id=opinion.pk,
                author_id=kestrel.pk,
                client_request_id=reply_key,
                body="Leave enough room for the imaginary ferry passengers.",
            )
            represent(opinion_id=opinion.pk, viewer_id=kestrel.pk)
        except ParticipationError as exc:
            raise CommandError(f"Fictional discussion refused: {exc.code}.") from None
        self.stdout.write("Fictional discussion seeded. Demo authors cannot sign in.")
