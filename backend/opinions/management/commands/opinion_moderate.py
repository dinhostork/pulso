"""Dry-run-first, audited moderation from the operator shell."""

from django.core.management.base import BaseCommand, CommandError

from accounts.models import User
from api.http import parse_product_id
from opinions.application.moderation import (
    dismiss_reports,
    preview_moderation,
    remove_content,
    reset_author_display_name,
    restore_content,
)
from opinions.application.participation import ParticipationError
from opinions.models import ReportReason

_ACTIONS = {"remove": remove_content, "restore": restore_content, "dismiss": dismiss_reports}


class Command(BaseCommand):
    help = "Preview an Opinion Core moderation action; specify --apply to commit it."

    def add_arguments(self, parser):
        subcommands = parser.add_subparsers(dest="operation", required=True)
        for operation in _ACTIONS:
            sub = subcommands.add_parser(operation)
            target = sub.add_mutually_exclusive_group(required=True)
            target.add_argument("--opinion")
            target.add_argument("--reply")
            sub.add_argument("--reason", required=True, choices=tuple(ReportReason.values))
            self._add_actor_options(sub)
        reset = subcommands.add_parser("reset-display-name")
        reset.add_argument("--user", required=True)
        self._add_actor_options(reset)

    @staticmethod
    def _add_actor_options(parser):
        parser.add_argument("--actor", required=True)
        parser.add_argument("--note", default="")
        parser.add_argument("--apply", action="store_true")

    def handle(self, *args, **options):
        operation, apply, note = options["operation"], options["apply"], options["note"]
        if len(note) > 500 or "\x00" in note:
            raise CommandError("The note must be at most 500 characters and may not contain NUL.")
        actor = User.objects.filter(
            username=options["actor"], is_active=True, is_staff=True
        ).first()
        if actor is None:
            raise CommandError("The actor must be an existing active staff account.")
        mode = "Applied" if apply else "Dry run"
        if operation == "reset-display-name":
            user = User.objects.filter(username=options["user"]).first()
            if user is None:
                raise CommandError("The target account does not exist.")
            if apply:
                reset_author_display_name(user=user, actor=actor, note=note)
            self.stdout.write(f"{mode}: reset-display-name for account {user.pk}.")
            return
        kind = "opinion" if options.get("opinion") is not None else "reply"
        target_id = parse_product_id(options[kind])
        if target_id is None:
            raise CommandError("The target must be a positive decimal ID.")
        try:
            if apply:
                count = _ACTIONS[operation](
                    kind=kind,
                    target_id=target_id,
                    reason=options["reason"],
                    actor=actor,
                    note=note,
                )
            else:
                count = preview_moderation(operation, kind=kind, target_id=target_id)
        except ParticipationError as exc:
            raise CommandError(f"Moderation refused: {exc.code}.") from None
        self.stdout.write(f"{mode}: {operation} {kind} {target_id}; reports affected: {count}.")
