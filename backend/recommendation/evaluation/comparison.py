"""Rank the local Stories for a corpus persona with Latest, the rule and the model (#141).

Reads News tables only: no account exists or is created, and the Recommendation
tables need not exist. The persona's signals are fictional Stories, so their IDs
are negative here and can never match a local Story.
"""

from dataclasses import dataclass

from django.utils import timezone

from news.application.ranking_reads import ranking_candidates
from news.application.story_read import MAX_STORY_BATCH, factual_snapshot, story_cards
from recommendation.application.ordering import CANDIDATE_LIMIT, Order, Ranker, order_candidates
from recommendation.evaluation.personas import corpus_vectors, reader_signals, recorded_model_key
from recommendation.evaluation.ranking_corpus import Persona, RankingCorpus, read_corpus


class ComparisonRefused(ValueError):
    """The message says what is missing."""


@dataclass(frozen=True)
class Comparison:
    corpus: RankingCorpus
    persona: Persona
    candidate_count: int
    #: The first local Story IDs of each order.
    latest: tuple[int, ...]
    rule: Order
    model: Order
    titles: dict[int, str]


def compare(persona_id: str, *, limit: int, seed: int) -> Comparison:
    corpus = read_corpus()
    names = [persona.id for persona in corpus.personas]
    if persona_id not in names:
        raise ComparisonRefused(f"Unknown persona. Choose one of: {', '.join(names)}.")
    persona = corpus.persona(persona_id)
    with factual_snapshot():
        candidates = ranking_candidates(limit=CANDIDATE_LIMIT)
        if candidates.model_key != recorded_model_key():
            raise ComparisonRefused(
                f"The personas have vectors of {recorded_model_key()}, and News uses "
                f"{candidates.model_key}."
            )
        now = timezone.now()
        reader = reader_signals(
            persona,
            corpus_vectors(corpus),
            story_ids={name: -number for number, name in enumerate(corpus.stories, 1)},
            now=now,
        )
        orders = {
            ranker: order_candidates(candidates, reader, now=now, seed=seed, ranker=ranker)
            for ranker in Ranker
        }
        if orders[Ranker.MODEL].fallback_reason is not None:
            raise ComparisonRefused(
                f"The ranking model cannot be used: {orders[Ranker.MODEL].fallback_reason}."
            )
        latest = tuple(item.story_id for item in candidates.stories[:limit])
        shown = {
            *latest,
            *(card.story_id for order in orders.values() for card in order.ranking.cards[:limit]),
        }
        ids, titles = sorted(shown), {}
        for start in range(0, len(ids), MAX_STORY_BATCH):
            cards = story_cards(ids[start : start + MAX_STORY_BATCH])
            titles |= {pk: card.title for pk, card in cards.items()}
    return Comparison(
        corpus=corpus,
        persona=persona,
        candidate_count=len(candidates.stories),
        latest=latest,
        rule=orders[Ranker.RULE],
        model=orders[Ranker.MODEL],
        titles=titles,
    )
