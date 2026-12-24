"""Account deletion removes every Recommendation row and previews the same counts (#127)."""

from dataclasses import asdict

import pytest
from django.apps import apps
from django.contrib.auth import get_user_model

from accounts.application.deletion import (
    AccountDeletionFailed,
    delete_account,
    preview_account_deletion,
)
from opinions.application.erasure import DiscussionErasureError
from recommendation.application.account_counts import account_recommendation_counts
from tests.recommendation.rows import make_every_row

pytestmark = pytest.mark.django_db(transaction=True)

EXPECTED = {
    "recommendation_preferences": 1,
    "interest_areas": 1,
    "story_dismissals": 1,
    "interest_profiles": 1,
    "interest_profile_entries": 2,
}


def stored():
    return {
        model._meta.model_name: model.objects.count()
        for model in apps.get_app_config("recommendation").get_models()
    }


@pytest.fixture
def readers(make_story):
    story, _ = make_story(1)
    users = [get_user_model().objects.create_user(username=name) for name in ("leaving", "staying")]
    for user in users:
        make_every_row(user, story)
    return users


def test_preview_counts_match_what_deletion_removes(readers):
    leaving, staying = readers
    before = stored()
    preview = preview_account_deletion(leaving)
    assert asdict(preview.recommendation) == EXPECTED
    assert stored() == before

    summary = delete_account(leaving)
    assert summary.recommendation == preview.recommendation
    # The two readers have equal rows, so exactly half of every table is left.
    assert stored() == {name: count // 2 for name, count in before.items()}
    assert sum(before.values()) - sum(stored().values()) == sum(EXPECTED.values())
    assert asdict(account_recommendation_counts(staying.pk)) == EXPECTED


def test_a_failed_deletion_keeps_every_row(readers, monkeypatch):
    before = stored()

    def fail(user):
        raise DiscussionErasureError

    monkeypatch.setattr("accounts.application.deletion.erase_discussion_participation", fail)
    with pytest.raises(AccountDeletionFailed):
        delete_account(readers[0])
    assert stored() == before


def test_a_rolled_back_deletion_keeps_every_row(readers, monkeypatch):
    before = stored()
    delete = get_user_model().delete

    def delete_then_fail(self, *args, **kwargs):
        delete(self, *args, **kwargs)
        raise RuntimeError("after the cascade")

    monkeypatch.setattr(get_user_model(), "delete", delete_then_fail)
    with pytest.raises(RuntimeError):
        delete_account(readers[0])
    assert stored() == before
