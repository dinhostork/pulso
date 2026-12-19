"""Integrity of the Opinion evaluation corpus, its loader and its recording (#91)."""

import copy
import json
import re
import time
from collections import Counter
from itertools import combinations

import pytest

from opinions.domain.lifecycle import ContentState, PositionState, PositionValue
from opinions.models import Opinion, Position
from semantic.local_embeddings import LocalEmbeddingProvider
from tests.opinions.opinion_corpus import (
    CORPUS_PATH,
    POSITIONS,
    CorpusError,
    load_corpus,
    read_corpus,
)
from tests.opinions.recorded_embeddings import (
    RECORDING_PATH,
    RecordedEmbeddingProvider,
    corpus_inputs,
    decode,
    record,
    recording_problems,
    text_key,
)

README = CORPUS_PATH.parent / "README.md"
ARGUED = (PositionValue.SUPPORT, PositionValue.OPPOSE, PositionValue.PARTIAL)


@pytest.fixture(scope="module")
def corpus():
    return read_corpus()


def words(text):
    return set(re.findall(r"[a-z']+", text.lower()))


def jaccard(left, right):
    return len(words(left) & words(right)) / len(words(left) | words(right))


# --- shape ---------------------------------------------------------------------------


def test_at_least_four_stories_of_40_to_60_opinions_across_all_positions(corpus):
    assert len(corpus.stories) >= 4
    for story in corpus.stories:
        assert 40 <= len(story.opinions) <= 60, story.id
        assert {opinion.position for opinion in story.opinions} == set(POSITIONS)


def test_every_argued_partition_has_paraphrase_groups_of_3_to_8(corpus):
    groups = corpus.groups()
    for story in corpus.stories:
        for position in ARGUED:
            partition_groups = {o.group for o in story.partition(position) if not o.is_singleton}
            assert partition_groups, (story.id, position)
            for group in partition_groups:
                assert 3 <= len(groups[group]) <= 8, group


def test_small_groups_are_exactly_three_near_paraphrases_in_a_partition_of_3_to_5(corpus):
    small = corpus.small_groups()
    assert small
    flagged = {o.group for o in corpus.opinions if "small_group" in o.cases}
    assert flagged == set(small)
    for group in small:
        members = corpus.groups()[group]
        assert all("small_group" in member.cases for member in members)
        assert min(jaccard(a.body, b.body) for a, b in combinations(members, 2)) >= 0.4, group


def test_singletons_and_off_topic_opinions_must_stay_unassigned(corpus):
    singletons = [o for o in corpus.opinions if o.is_singleton]
    off_topic = [o for o in corpus.opinions if "off_topic" in o.cases]
    assert len(singletons) >= 4 * len(corpus.stories)
    assert off_topic and all(o.is_singleton for o in off_topic)
    # A partition with no group at all: nothing there may be grouped.
    assert any(
        story.partition(position) and all(o.is_singleton for o in story.partition(position))
        for story in corpus.stories
        for position in POSITIONS
    )


def test_hard_negatives_share_vocabulary_across_groups_of_one_partition(corpus):
    pairs = 0
    for story in corpus.stories:
        for position in POSITIONS:
            flagged = [o for o in story.partition(position) if "hard_negative" in o.cases]
            for left, right in combinations(flagged, 2):
                if left.group != right.group:
                    assert words(left.body) & words(right.body) - {"the", "a", "of", "is"}
                    pairs += 1
    assert pairs >= 3


def test_near_duplicates_have_a_near_identical_partner_in_their_group(corpus):
    flagged = [o for o in corpus.opinions if "near_duplicate" in o.cases]
    assert len(flagged) >= 4
    for opinion in flagged:
        partners = [
            other for other in flagged if other.id != opinion.id and other.group == opinion.group
        ]
        assert partners, opinion.id
        assert max(jaccard(opinion.body, other.body) for other in partners) >= 0.7, opinion.id


def test_multi_argument_opinions_carry_their_primary_group(corpus):
    flagged = [o for o in corpus.opinions if "multi_argument" in o.cases]
    assert len(flagged) >= len(corpus.stories)
    assert all(not o.is_singleton for o in flagged)


def test_counterpoint_groups_pair_support_with_oppose_and_reach_partial(corpus):
    positions = {}
    for opinion in corpus.opinions:
        if opinion.counterpoint_group:
            positions.setdefault(opinion.counterpoint_group, set()).add(opinion.position)
    assert all(len(found) >= 2 for found in positions.values()), positions
    assert any(
        {PositionValue.SUPPORT, PositionValue.OPPOSE} <= found for found in positions.values()
    )
    assert any(PositionValue.PARTIAL in found for found in positions.values())
    assert PositionValue.UNDECIDED not in set().union(*positions.values())


def test_bodies_follow_the_phase_4_text_rules(corpus):
    for opinion in corpus.opinions:
        assert 1 <= len(opinion.body) <= 500
        assert opinion.body.count("\n") <= 20


# --- schema refusals -----------------------------------------------------------------


def write_variant(tmp_path, change):
    document = json.loads(CORPUS_PATH.read_text(encoding="utf-8"))
    variant = copy.deepcopy(document)
    change(variant)
    path = tmp_path / "corpus.json"
    path.write_text(json.dumps(variant), encoding="utf-8")
    return path


def first_opinion(document):
    return document["stories"][0]["opinions"][0]


@pytest.mark.parametrize(
    "change",
    [
        pytest.param(lambda d: first_opinion(d).update(vector=[0.1]), id="engine-field"),
        pytest.param(lambda d: first_opinion(d).update(similarity=0.9), id="similarity-field"),
        pytest.param(lambda d: first_opinion(d).update(position="MAYBE"), id="unknown-position"),
        pytest.param(lambda d: first_opinion(d).update(cases=["sarcasm"]), id="unknown-case"),
        pytest.param(lambda d: first_opinion(d).update(body=" padded "), id="unnormalized"),
        pytest.param(lambda d: first_opinion(d).update(body="x" * 501), id="too-long"),
        pytest.param(
            lambda d: d["stories"][0]["opinions"][1].update(id=first_opinion(d)["id"]),
            id="repeated-id",
        ),
        pytest.param(
            lambda d: d["stories"][0]["opinions"][1].update(body=first_opinion(d)["body"]),
            id="repeated-body",
        ),
        pytest.param(
            lambda d: first_opinion(d).update(position="OPPOSE"), id="group-spans-partitions"
        ),
        pytest.param(
            lambda d: d["stories"][0]["opinions"][14].update(counterpoint_group="fares-cp-money"),
            id="counterpoint-on-singleton",
        ),
        pytest.param(
            lambda d: d["stories"][0]["opinions"][15].update(group="fares-sup-air"),
            id="off-topic-in-a-group",
        ),
        pytest.param(lambda d: d.update(language="pt"), id="not-english"),
    ],
)
def test_schema_refuses_invalid_records(tmp_path, change):
    with pytest.raises(CorpusError):
        read_corpus(write_variant(tmp_path, change))


# --- README --------------------------------------------------------------------------


def test_readme_counts_match_the_corpus(corpus):
    rows = dict(re.findall(r"^\| `([a-z_]+)` \| (\d+) \|", README.read_text(), re.MULTILINE))
    assert {name: int(count) for name, count in rows.items()} == corpus.case_counts()


def test_readme_states_that_figures_are_synthetic():
    assert "synthetic" in README.read_text().lower()


# --- loading through the Phase 4 services --------------------------------------------


@pytest.mark.django_db
def test_corpus_loads_as_published_opinions_with_active_positions(corpus):
    started = time.monotonic()
    loaded = load_corpus(corpus)
    assert time.monotonic() - started < 10

    assert len(loaded.opinion_ids) == len(corpus.opinions)
    rows = Opinion.objects.in_bulk(list(loaded.opinion_ids.values()))
    for opinion in corpus.opinions:
        row = rows[loaded.opinion_ids[opinion.id]]
        assert row.state == ContentState.PUBLISHED
        assert row.story_id == loaded.story_ids[opinion.story]
        assert (row.position, row.body, row.revision) == (opinion.position, opinion.body, 1)
        position = Position.objects.get(story_id=row.story_id, user_id=row.author_id)
        assert (position.state, position.value) == (PositionState.ACTIVE, opinion.position)
    assert Position.objects.count() == len(corpus.opinions)
    labels = loaded.labels()
    assert Counter(label.group is None for label in labels.values())[True] == sum(
        1 for opinion in corpus.opinions if opinion.is_singleton
    )


# --- recorded vectors ----------------------------------------------------------------


def test_recording_has_one_finite_vector_per_opinion_under_one_model_key():
    assert RECORDING_PATH.exists(), (
        "Record the corpus vectors: uv run --locked --group embeddings "
        "python -m tests.opinions.recorded_embeddings"
    )
    document = json.loads(RECORDING_PATH.read_text(encoding="utf-8"))
    assert recording_problems(document, corpus_inputs()) == []
    provider = RecordedEmbeddingProvider()
    assert provider.identity == LocalEmbeddingProvider.identity
    assert len(provider.embed(corpus_inputs())) == len(corpus_inputs())


def test_recording_problems_name_what_is_wrong():
    identity = LocalEmbeddingProvider.identity
    texts = ["one", "two"]
    good = {
        "model_key": identity.model_key,
        "dimension": identity.dimension,
        "vectors": {
            text_key("one"): _encoded([0.5] * identity.dimension),
            text_key("two"): _encoded([0.25] * identity.dimension),
        },
    }
    assert recording_problems(good, texts) == []
    broken = copy.deepcopy(good)
    broken["model_key"] = "other"
    broken["vectors"][text_key("two")] = _encoded([float("nan")] * identity.dimension)
    broken["vectors"]["f" * 64] = _encoded([0.0] * identity.dimension)
    problems = recording_problems(broken, texts + ["three"])
    assert any("model_key" in problem for problem in problems)
    assert any("not finite" in problem for problem in problems)
    assert any("no vector" in problem for problem in problems)
    assert any("no corpus Opinion" in problem for problem in problems)


def _encoded(values):
    from tests.semantic.recorded import encode

    return encode(values)


@pytest.mark.local_embedding
def test_recording_is_reproduced_bit_for_bit_by_the_local_weights():
    """Opt-in: the stored vectors are exactly what the pinned model produces."""

    pytest.importorskip("fastembed")
    live = record()
    stored = json.loads(RECORDING_PATH.read_text(encoding="utf-8"))
    assert live["model_key"] == stored["model_key"]
    assert live["vectors"] == stored["vectors"]
    for text in corpus_inputs():
        assert len(decode(live["vectors"][text_key(text)])) == stored["dimension"]
