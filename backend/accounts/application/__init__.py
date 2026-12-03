"""Account-owned profile writes."""

from django.db import transaction

from accounts.models import User


@transaction.atomic
def set_display_name(user: User, name: str | None) -> tuple[User, bool]:
    current = User.objects.select_for_update().get(pk=user.pk)
    changed = current.display_name != name
    if changed:
        current.display_name = name
        current.save(update_fields=["display_name"])
    return current, changed


def reset_display_name(user: User) -> None:
    """Clear the public display name without changing the login identity."""
    set_display_name(user, None)
