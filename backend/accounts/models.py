from django.contrib.auth.models import AbstractUser
from django.db import models
from django.db.models.functions import Length
from django.db.models.lookups import GreaterThanOrEqual, LessThanOrEqual


class User(AbstractUser):
    """Stable account identity using Django's standard password behavior."""

    display_name = models.CharField(max_length=40, null=True, blank=True)

    class Meta(AbstractUser.Meta):
        constraints = [
            models.CheckConstraint(
                condition=models.Q(display_name__isnull=True)
                | (
                    GreaterThanOrEqual(Length("display_name"), 2)
                    & LessThanOrEqual(Length("display_name"), 40)
                ),
                name="accounts_user_display_name_length",
            ),
        ]
