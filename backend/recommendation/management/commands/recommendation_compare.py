"""Rank the local Stories for a fictional persona, for manual review (#141)."""

import json

from django.core.management.base import BaseCommand, CommandError

from recommendation.evaluation.comparison import ComparisonRefused, compare

from ._operator import line


class Command(BaseCommand):
    help = (
        "Show Latest, the rule and the model side by side for one persona of the evaluation "
        "corpus. Reads local Stories only; it creates no account and writes nothing."
    )

    def add_arguments(self, parser):
        parser.add_argument("--persona", required=True)
        parser.add_argument("--limit", type=int, default=20, help="Places to show, 1 to 50.")
        parser.add_argument("--seed", type=int, default=0, help="Chooses the exploration cards.")

    def handle(self, *args, **options):
        limit = options["limit"]
        if not 1 <= limit <= 50:
            raise CommandError("--limit must be between 1 and 50.")
        try:
            found = compare(options["persona"], limit=limit, seed=options["seed"])
        except ComparisonRefused as refusal:
            raise CommandError(str(refusal)) from None
        self._persona(found)
        rule, model = (order.ranking.cards[:limit] for order in (found.rule, found.model))
        self._write(
            candidates=found.candidate_count,
            same_place_in_rule_and_model=sum(a == b for a, b in zip(rule, model)),
            rule_cards_in_latest=len({card.story_id for card in rule} & set(found.latest)),
            model_cards_in_latest=len({card.story_id for card in model} & set(found.latest)),
        )
        self._write(rule_key=found.rule.ranking_key, model_key=found.model.ranking_key)
        for number, cards in enumerate(zip(found.latest, rule, model), 1):
            latest, *ranked = cards
            by_rule, by_model = (f"{card.story_id}:{card.reason or '-'}" for card in ranked)
            self._write(place=number, latest=latest, rule=by_rule, model=by_model)
        for story_id, title in found.titles.items():
            self._write(story_id=story_id, title=json.dumps(title, ensure_ascii=False))

    def _persona(self, found):
        persona = found.persona
        self._write(
            persona=persona.id,
            interests=",".join(persona.interests) or None,
            chosen_areas=",".join(persona.areas) or None,
        )
        for signal in persona.signals:
            title = found.corpus.stories[signal.story].title
            self._write(fictional_signal=signal.kind, title=json.dumps(title, ensure_ascii=False))

    def _write(self, **values):
        self.stdout.write(line(**values))
