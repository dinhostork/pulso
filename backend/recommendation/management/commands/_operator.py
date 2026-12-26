"""Shared helpers for the Recommendation operator commands.

The leading underscore keeps this module out of Django's command discovery.
"""

from django.contrib.auth import get_user_model
from django.core.management.base import CommandError


def resolve_user_id(username: str) -> int:
    user_id = (
        get_user_model().objects.filter(username=username).values_list("pk", flat=True).first()
    )
    if user_id is None:
        raise CommandError("No account with this username.")
    return user_id


def shown(value) -> str:
    """A value for one `key=value` line; `-` when there is none."""

    if value is None:
        return "-"
    if isinstance(value, bool):
        return "yes" if value else "no"
    return str(value)


def line(**values) -> str:
    return " ".join(f"{name}={shown(value)}" for name, value in values.items())
