import io
from types import SimpleNamespace

import pytest
from django.core.cache import cache
from django.test import Client
from rest_framework_simplejwt.tokens import AccessToken

from accounts.application import reset_display_name
from accounts.domain import InvalidDisplayName, normalize_display_name
from accounts.models import User
from api.http import bounded_json_body

URL = "/api/auth/me"


@pytest.mark.parametrize(
    ("raw", "name"),
    [
        ("ab", "ab"),
        ("x" * 40, "x" * 40),
        ("  Cafe\u0301   Silva ", "Café Silva"),
        ("A 👩\u200d💻", "A 👩\u200d💻"),
        ("אב\u200e", "אב\u200e"),
        ("a\u00a0b", "a b"),
    ],
)
def test_normalize_display_name(raw, name):
    assert normalize_display_name(raw) == name


@pytest.mark.parametrize(
    "raw",
    [
        "x",
        "x" * 41,
        "",
        "   ",
        "👩\u200d💻",
        None,
        42,
        "a\nb",
        "a\tb",
        "a\x00b",
        "a\x7fb",
        "a\x85b",
        "a\u202eb",
        "a\u2066b",
        "a\u2028b",
        "a\ud800b",
        "PULSO",
        " pulso   TEAM ",
        "MoDeRaToR",
        "moderation",
        "ADMIN",
        "administrator",
        "deleted",
        "deleted account",
        "removed",
    ],
)
def test_reject_invalid_display_name(raw):
    with pytest.raises(InvalidDisplayName):
        normalize_display_name(raw)


@pytest.mark.parametrize(
    ("raw", "size", "expected"),
    [
        (b'{"k":1}', 7, 200),
        (b'{"k":1}', 6, 413),
        (b'{"k":NaN}', 100, 400),
        (b'{"k":Infinity}', 100, 400),
        (b'{"k":1,"k":2}', 100, 400),
        (b"[]", 100, 400),
        (b"\xff", 100, 400),
    ],
)
def test_bounded_json_uses_actual_bytes(raw, size, expected):
    request = SimpleNamespace(META={}, content_type="application/json", stream=io.BytesIO(raw))
    result, error = bounded_json_body(request, max_bytes=size)
    assert (error.status_code if error is not None else 200) == expected
    assert (result is not None) == (expected == 200)


@pytest.fixture
def account_client():
    cache.clear()
    user = User.objects.create_user(username="private-login")
    client = Client(HTTP_AUTHORIZATION=f"Bearer {AccessToken.for_user(user)}")
    yield user, client
    cache.clear()


@pytest.mark.django_db
def test_profile_get_patch_and_reset(account_client, caplog):
    user, client = account_client
    assert client.get(URL).json() == {
        "id": user.id,
        "username": user.username,
        "display_name": None,
    }
    for _ in range(2):
        response = client.patch(URL, {"display_name": "  Alice  Silva "}, "application/json")
        assert response.status_code == 200
        assert response["Cache-Control"] == "private, no-store"
        assert response.json()["display_name"] == "Alice Silva"
    records = [record for record in caplog.records if record.getMessage() == "profile_update"]
    assert [record.outcome for record in records] == ["updated", "unchanged"]
    assert all("Alice" not in str(record.__dict__) for record in records)
    reset_display_name(user)
    assert client.get(URL).json()["display_name"] is None


@pytest.mark.django_db
@pytest.mark.parametrize(
    ("body", "status", "code"),
    [
        ('{"display_name":"Jane","username":"other"}', 400, "validation_error"),
        ('{"password":"other"}', 400, "validation_error"),
        ('{"display_name":"\\ud800"}', 400, "validation_error"),
        ('{"display_name":null}', 400, "validation_error"),
        ('{"display_name":"' + "a" * 16384 + '"}', 413, "request_too_large"),
    ],
)
def test_profile_rejects_invalid_json(account_client, body, status, code):
    user, client = account_client
    response = client.patch(URL, body, "application/json")
    assert response.status_code == status
    assert response.json()["code"] == code
    assert response["Cache-Control"] == "private, no-store"
    user.refresh_from_db()
    assert user.display_name is None


@pytest.mark.django_db
def test_profile_throttles_only_writes(account_client):
    _, client = account_client
    for _ in range(10):
        assert client.patch(URL, {"display_name": "Jane"}, "application/json").status_code == 200
    response = client.patch(URL, {"display_name": "Jane"}, "application/json")
    assert response.status_code == 429
    assert response.json()["code"] == "rate_limited"
    assert int(response["Retry-After"]) > 0
    assert response["Cache-Control"] == "private, no-store"
    assert client.get(URL).status_code == 200


def test_profile_remains_private_for_anonymous_client():
    client = Client()
    for response in [client.get(URL), client.patch(URL, "{}", "application/json")]:
        assert response.status_code == 401
        assert response["Cache-Control"] == "private, no-store"


@pytest.mark.django_db(transaction=True)
def test_profile_migration_preserves_existing_accounts_and_bookmarks():
    from django.db import connection
    from django.db.migrations.executor import MigrationExecutor

    previous = [("accounts", "0001_initial")]
    current = [("accounts", "0002_user_display_name")]
    executor = MigrationExecutor(connection)
    executor.migrate(previous)
    historical = executor.loader.project_state(previous + [("reading", "0002_feedimpression")]).apps
    try:
        account = historical.get_model("accounts", "User").objects.create(username="existing")
        story = historical.get_model("news", "Story").objects.create(language="en")
        bookmarks = historical.get_model("reading", "Bookmark").objects
        bookmark_id = bookmarks.create(user_id=account.pk, story_id=story.pk).pk

        MigrationExecutor(connection).migrate(current)
        assert User.objects.get(pk=account.pk).display_name is None
        User.objects.filter(pk=account.pk).update(display_name="Public name")

        MigrationExecutor(connection).migrate(previous)
        assert bookmarks.get(pk=bookmark_id).user_id == account.pk
        assert (
            historical.get_model("accounts", "User").objects.get(pk=account.pk).username
            == "existing"
        )
    finally:
        MigrationExecutor(connection).migrate(current)

    assert User.objects.get(pk=account.pk).display_name is None
