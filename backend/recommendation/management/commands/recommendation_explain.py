"""Explain the For you order of one account (#141)."""

from django.core.management.base import BaseCommand

from recommendation.application.inspection import explain, signal_counts
from recommendation.domain.ranking import Place

from ._operator import line, resolve_user_id


class Command(BaseCommand):
    help = (
        "Show the signal counts, slot counts and ranking key of one account. "
        "--show-content adds Story IDs, areas and reasons to stdout."
    )

    def add_arguments(self, parser):
        parser.add_argument("--user", required=True, help="Username.")
        parser.add_argument("--show-content", action="store_true")

    def handle(self, *args, **options):
        found = explain(resolve_user_id(options["user"]))
        self._write(state=found.state, notice_seen=found.notice_seen, refused=found.refused)
        if found.order is None:
            return
        order, ranking = found.order, found.order.ranking
        self._write(profile="current" if found.signals.profile_stored else "built_in_memory")
        self._write(**{f"{k}_signals": v for k, v in signal_counts(found.signals).items()})
        self._write(
            candidates=order.candidate_count,
            ordered=len(ranking.cards),
            personalized=ranking.personalized,
            ranker=order.ranker,
            fallback_reason=order.fallback_reason,
        )
        self._write(ranking_key=order.ranking_key)
        for place in Place:
            self._write(
                slot=place.name,
                cards=ranking.filled.get(place, 0),
                shortfall=ranking.shortfalls.get(place, 0),
            )
        if options["show_content"]:
            self._content(found.signals.reader, ranking.cards)

    def _content(self, reader, cards):
        # Neither the time of a signal nor its weight, which would tell a long read from an open.
        for area in reader.areas:
            self._write(signal="AREA", area=area)
        for item in reader.stories:
            self._write(signal=item.kind, story_id=item.story_id)
        for item in reader.dismissals:
            self._write(signal="DISMISSED", story_id=item.story_id)
        for number, card in enumerate(cards, 1):
            self._write(place=number, story_id=card.story_id, reason=card.reason, area=card.area)

    def _write(self, **values):
        self.stdout.write(line(**values))
