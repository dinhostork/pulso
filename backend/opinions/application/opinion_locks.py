"""Shared locks for discussion writes that do not modify their parent Opinion."""

from dataclasses import dataclass

from django.db import connection

from news.application.story_read import lock_story_for_participation
from opinions.application.participation import ParticipationError
from opinions.models import Opinion


@dataclass(frozen=True)
class LockedOpinion:
    state: str
    author_id: int | None
    revision: int


def lock_opinion_for_discussion(opinion_id: int, story_id: int) -> LockedOpinion:
    """Take Story then Opinion shared locks in the caller's transaction."""
    lock_story_for_participation(story_id)
    fields = Opinion._meta
    quote = connection.ops.quote_name
    table, pk = quote(fields.db_table), quote(fields.pk.column)
    selected = ", ".join(
        quote(fields.get_field(field).column) for field in ("state", "author", "revision")
    )
    with connection.cursor() as cursor:
        cursor.execute(f"SELECT {selected} FROM {table} WHERE {pk} = %s FOR SHARE", [opinion_id])
        row = cursor.fetchone()
    if row is None:
        raise ParticipationError("opinion_not_found")
    return LockedOpinion(*row)
