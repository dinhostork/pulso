"""Rebuild stored interest profiles; a dry run by default (#141)."""

from django.core.management.base import BaseCommand, CommandError

from recommendation.application.profiles import RebuildOutcome, active_accounts, rebuild_accounts

from ._operator import line, resolve_user_id


class Command(BaseCommand):
    help = (
        "Rebuild the profile of one account or of every active account from its signals, as the "
        "hourly sweep does. Without --apply it only counts what would change."
    )

    def add_arguments(self, parser):
        which = parser.add_mutually_exclusive_group(required=True)
        which.add_argument("--user", help="Username.")
        which.add_argument("--all", action="store_true", help="Every active account.")
        parser.add_argument("--apply", action="store_true", help="Store the profiles.")

    def handle(self, *args, **options):
        if options["all"]:
            # One short-lived list of IDs; each account is then read and stored on its own.
            user_ids = list(active_accounts().order_by("user_id").values_list("user_id", flat=True))
        else:
            user_ids = [resolve_user_id(options["user"])]
        outcomes, failed = rebuild_accounts(user_ids, apply=options["apply"])
        self.stdout.write(
            line(
                mode="apply" if options["apply"] else "dry_run",
                accounts=len(user_ids),
                **{outcome.value: outcomes[outcome] for outcome in RebuildOutcome},
                failed=failed,
            )
        )
        if failed:
            raise CommandError("Some profiles could not be rebuilt.")
