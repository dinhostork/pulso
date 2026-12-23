"""Shared argument helpers for the Opinion operator commands.

The leading underscore keeps this module out of Django's command discovery.
"""

from django.core.management.base import CommandError

from accounts.models import User
from api.http import parse_product_id
from news.models import Story
from opinions.serializers import utc_string


def resolve_actor(username: str) -> User:
    actor = User.objects.filter(username=username, is_active=True, is_staff=True).first()
    if actor is None:
        raise CommandError("The actor must be an existing active staff account.")
    return actor


def add_apply_options(parser) -> None:
    parser.add_argument("--apply", action="store_true", help="Perform the change.")
    parser.add_argument("--actor", help="Active staff username; required with --apply.")


def resolve_apply(options) -> str:
    """The mode to print: a dry run, or an application by a named operator.

    The name goes to stdout only. Engine logs never identify an account.
    """

    if options["actor"] is None:
        if options["apply"]:
            raise CommandError("--apply requires --actor.")
        return "mode=dry_run"
    actor = resolve_actor(options["actor"])
    return f"mode=apply actor={actor.username}" if options["apply"] else "mode=dry_run"


def resolve_story(identifier) -> int:
    story_id = parse_product_id(str(identifier))
    if story_id is None:
        raise CommandError("The Story must be a positive decimal ID.")
    if not Story.objects.filter(pk=story_id).exists():
        raise CommandError(f"No Story with id {story_id}.")
    return story_id


def shown(value) -> str:
    """A value for one `key=value` line; `-` when there is none."""

    if value is None or value == "":
        return "-"
    if isinstance(value, bool):
        return "yes" if value else "no"
    return str(value)


def stamp(value) -> str:
    return shown(utc_string(value))
