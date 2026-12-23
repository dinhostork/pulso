"""Read-only consistency audit for Opinion Core participation and the Opinion Engine."""

from django.core.management.base import BaseCommand, CommandError

from opinions.application.integrity import audit


class Command(BaseCommand):
    help = "Audit Opinions, Positions and derived rows without writing to the database."

    def handle(self, *args, **options):
        errors, information = audit()
        for name, count in {**errors, **information}.items():
            self.stdout.write(f"{name}={count}")
        if any(errors.values()):
            raise CommandError("Opinion integrity check failed.")
