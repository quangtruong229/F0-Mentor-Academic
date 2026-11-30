"""Read-only SQLite and numeric validation helpers shared by the SSI pipeline."""
from decimal import Decimal, InvalidOperation
import sqlite3


def readonly(path):
    return sqlite3.connect(path.as_uri() + "?mode=ro&immutable=1", uri=True)


def number(value):
    try:
        value = Decimal(str(value))
        return value if value.is_finite() else None
    except InvalidOperation:
        return None
