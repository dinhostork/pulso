from uuid import uuid4

import pytest
from django.db import connection, transaction
from django.utils import timezone

from opinions.application.discussion_read import _discussion_snapshot
from opinions.models import Opinion, Reply

pytestmark = pytest.mark.django_db(transaction=True)


def create_opinion(
    story, author, *, position="SUPPORT", body="An opinion.", state="PUBLISHED", revision=1
):
    return Opinion.objects.create(
        story=story,
        author=author,
        state=state,
        client_request_id=uuid4(),
        revision=revision,
        position=None if state == "DELETED" else position,
        body="" if state == "DELETED" else body,
        state_changed_at=timezone.now(),
    )


def create_reply(opinion, author, *, body="A reply.", state="PUBLISHED"):
    return Reply.objects.create(
        opinion=opinion,
        author=author,
        state=state,
        client_request_id=uuid4(),
        body="" if state == "DELETED" else body,
        state_changed_at=timezone.now(),
    )


def test_discussion_snapshot_is_repeatable_read_only():
    with _discussion_snapshot(), connection.cursor() as cursor:
        cursor.execute(
            "SELECT current_setting('transaction_isolation'), current_setting('transaction_read_only')"
        )
        assert cursor.fetchone() == ("repeatable read", "on")
    with (
        transaction.atomic(),
        pytest.raises(RuntimeError, match="own transaction"),
        _discussion_snapshot(),
    ):
        pass
