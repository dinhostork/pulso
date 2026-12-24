"""Preview or apply an operator-initiated account erasure."""

import logging
from dataclasses import asdict

from django.core.management.base import BaseCommand, CommandError
from django.db import DatabaseError, transaction

from accounts.application.deletion import (
    AccountDeletionFailed,
    AccountDeletionRefused,
    delete_account,
    preview_account_deletion,
)
from accounts.models import User

logger = logging.getLogger("pulso.accounts.deletion")


def _log(outcome, **counts):
    logger.info(
        "account_delete",
        extra={
            "operation": "account_delete",
            "outcome": outcome,
            **{f"{name}_count": count for name, count in counts.items()},
        },
    )


class Command(BaseCommand):
    help = "Preview account erasure; pass --apply to erase the account and its authored text."

    def add_arguments(self, parser):
        parser.add_argument("--user", required=True, metavar="USERNAME")
        parser.add_argument("--apply", action="store_true")
        parser.add_argument("--allow-superuser", action="store_true")

    def handle(self, *args, **options):
        apply = options["apply"]
        try:
            user = User.objects.filter(username=options["user"]).first()
            if user is None:
                raise AccountDeletionRefused("The target account does not exist.")
            operation = delete_account if apply else preview_account_deletion
            result = operation(user, allow_superuser=options["allow_superuser"])
        except AccountDeletionRefused as exc:
            _log("refused")
            raise CommandError(str(exc)) from None
        except DatabaseError, AccountDeletionFailed:
            # Database diagnostics can include sensitive row data.
            _log("failed")
            raise CommandError("Account erasure failed; no changes were committed.") from None

        counts = {
            **asdict(result.discussion),
            **asdict(result.reading),
            **asdict(result.recommendation),
        }
        output = ", ".join(f"{name}={count}" for name, count in counts.items())
        if apply:
            transaction.on_commit(lambda: _log("deleted", **counts))
            self.stdout.write(f"Applied: {output}.")
        else:
            _log("dry_run", **counts)
            self.stdout.write(f"Dry run: {output}. Pass --apply to erase this account.")
