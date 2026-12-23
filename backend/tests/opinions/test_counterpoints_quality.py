"""Counterpoint quality gates on the synthetic Opinion corpus (#96).

Links the recorded corpus at the configured minimum (`counterpoint_calibration`).
Each gate states the value measured at calibration and the floor CI enforces;
both are recorded in docs/architecture/opinion-engine.md ("Counterpoints").
All figures are synthetic, never production accuracy.
"""

import pytest
from django.conf import settings

from tests.opinions import counterpoint_calibration as calibration
from tests.opinions.counterpoint_calibration import ENGINE, LABELLED, MUTUAL, ONE_SIDED

# (measured at calibration, floor enforced here)
PRECISION = (1.0, 1.0)
RECALL = (0.30, 0.25)


@pytest.fixture(scope="module")
def minimum():
    return settings.OPINIONS_COUNTERPOINT_MIN_SIMILARITY


@pytest.fixture(scope="module")
def labelled():
    return calibration.corpus_groups(LABELLED)


def test_calibration_uses_the_configured_grouping():
    assert calibration.CHOSEN_CORRECTION == settings.OPINIONS_GROUPING_CORRECTION
    assert calibration.CHOSEN_DISTANCE == settings.OPINIONS_GROUPING_MAX_DISTANCE


def test_links_between_labelled_groups_meet_their_floors(labelled, minimum):
    report = calibration.score(labelled, MUTUAL, minimum)
    assert report.relation_count > 0
    assert report.precision >= PRECISION[1], report
    assert report.correct_count / calibration.possible_sources(labelled) >= RECALL[1], report


def test_the_engine_groups_get_no_wrong_link(minimum):
    """Known limitation: at the minimum they get no link at all."""

    engine = calibration.corpus_groups(ENGINE)
    assert calibration.score(engine, MUTUAL, minimum).wrong_relations == ()
    # The closest pair is a wrong one, so the minimum has to stay above it.
    closest = calibration.pairs(engine)[0]
    assert not closest.same_point and closest.similarity < minimum


def test_mutual_choice_is_what_keeps_the_links_right(labelled, minimum):
    assert calibration.score(labelled, ONE_SIDED, minimum).precision < PRECISION[1]
