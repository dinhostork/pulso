"""Account lifecycle locks used before taking locks in another module."""

from django.db import connection

from accounts.models import User


def lock_active_account_for_participation(user_id: int) -> bool:
    """Fence new participation against account removal without serializing writers."""
    fields = User._meta
    quote = connection.ops.quote_name
    table, pk = quote(fields.db_table), quote(fields.pk.column)
    active = quote(fields.get_field("is_active").column)
    with connection.cursor() as cursor:
        cursor.execute(
            f"SELECT {pk} FROM {table} WHERE {pk} = %s AND {active} FOR KEY SHARE", [user_id]
        )
        return cursor.fetchone() is not None
