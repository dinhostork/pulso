"""Label sanity on the synthetic Opinion corpus (#95).

Labels every Perspective the engine forms on the recorded local-model vectors
at the configured defaults. Run with `-s` to see the table, which is recorded
in docs/architecture/opinion-engine.md ("Labels and representatives"). All
figures are synthetic.
"""

import pytest

from opinions.application.embeddings import configured_labeler, grouping_parameters
from opinions.domain.grouping import group_opinions
from opinions.domain.labels import opinion_terms
from tests.opinions import grouping_calibration as calibration
from tests.opinions.opinion_metrics import majority_group

# Any one of these says what the argument is about. One row per Perspective
# the engine forms; a new Perspective needs a row.
EXPECTED = {
    "fares-sup-traffic": {"cars", "streets", "traffic"},
    "fares-opp-budget": {"cost", "budget", "council"},
    "fares-par-targeted": {"students", "pensioners"},
    "fares-und-figures": {"figures", "cost"},
    "school-sup-teachers": {"teachers"},
    "school-opp-learning": {"behind", "struggling pupils", "learning"},
    "wind-sup-climate": {"fossil fuel", "replace fossil", "climate"},
    "wind-sup-bills": {"bills", "energy"},
    "wind-und-report": {"environmental report", "report"},
    "oldtown-par-hours": {"evenings", "weekends"},
    "oldtown-und-rarely": {"old town"},
}
# (measured, floor enforced here): labelled groups with a label, out of 38
LABELLED_GROUPS_WITH_A_LABEL = (33, 33)


@pytest.fixture(scope="module")
def data():
    return calibration.corpus_input()


def bodies_of(data, story):
    return {data.opinion_ids[opinion.id]: opinion.body for opinion in story.opinions}


def assert_shared_terms(members, terms, bodies):
    for term in terms:
        assert sum(term in opinion_terms(bodies[member]) for member in members) >= 2, term


def test_every_corpus_perspective_has_an_expected_term(data):
    labels = data.labels()
    table = {}
    for story in data.corpus.stories:
        groups = group_opinions(data.story_input(story.id), [], grouping_parameters()).groups
        bodies = bodies_of(data, story)
        members = [group.member_ids for group in groups]
        for ids, terms in zip(members, configured_labeler().label(members, bodies), strict=True):
            table[majority_group(labels, ids)] = terms
            assert_shared_terms(ids, terms, bodies)
    listing = "\n".join(f"{name:22} {', '.join(terms)}" for name, terms in table.items())
    print(f"\n{listing}")
    assert table.keys() == EXPECTED.keys(), listing
    missing = [name for name, terms in table.items() if not EXPECTED[name] & set(terms)]
    assert not missing, listing


def test_most_labelled_groups_have_a_label(data):
    """The groups as labelled by hand: some share no two words, and get no label."""

    labelled = 0
    for story in data.corpus.stories:
        groups = {}
        for opinion in story.opinions:
            if not opinion.is_singleton:
                groups.setdefault(opinion.group, []).append(data.opinion_ids[opinion.id])
        bodies = bodies_of(data, story)
        members = list(groups.values())
        for ids, terms in zip(members, configured_labeler().label(members, bodies), strict=True):
            assert_shared_terms(ids, terms, bodies)
            labelled += bool(terms)
    assert labelled >= LABELLED_GROUPS_WITH_A_LABEL[1]
