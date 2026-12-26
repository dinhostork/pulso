"""Read-only audit of profiles, retention and ranking files (#141)."""

from django.core.management.base import BaseCommand, CommandError

from recommendation.application.integrity import audit


class Command(BaseCommand):
    help = "Audit private Recommendation rows and the ranking files without writing."

    def handle(self, *args, **options):
        errors, information = audit()
        for name, count in {**errors, **information}.items():
            self.stdout.write(f"{name}={count}")
        if any(errors.values()):
            raise CommandError("Recommendation integrity check failed.")
