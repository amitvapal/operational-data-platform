"""Execute validated SQL inside a guaranteed-rolled-back read-only transaction.

Even if the guard misses something, ``SET TRANSACTION READ ONLY`` makes the
session reject any write at the database level, and the ``finally`` rollback
discards anything that did execute. Belt + suspenders.
"""
from __future__ import annotations

from datetime import date, datetime, time
from decimal import Decimal
from typing import Any

from sqlalchemy import text

from ..db import engine


def _serialize(value: Any) -> Any:
    """Convert a DB cell to a JSON-serializable Python value."""
    if value is None or isinstance(value, (str, int, float, bool)):
        return value
    if isinstance(value, Decimal):
        # Decimal is not JSON-native; float is good enough for display.
        return float(value)
    if isinstance(value, (datetime, date, time)):
        return value.isoformat()
    if isinstance(value, bytes):
        return value.decode("utf-8", errors="replace")
    # Fallback for UUIDs, IPs, etc.
    return str(value)


def execute_readonly(sql: str) -> tuple[list[str], list[list[Any]]]:
    """Run ``sql`` and return ``(columns, rows)`` of JSON-safe values.

    The transaction is always rolled back — read-only enforcement guarantees
    there's nothing to commit anyway, but explicit rollback also avoids
    leaving an open transaction on the pooled connection.
    """
    with engine.connect() as conn:
        trans = conn.begin()
        try:
            # Must be the FIRST statement in the transaction; PG rejects
            # SET TRANSACTION READ ONLY after a SELECT has executed.
            conn.execute(text("SET TRANSACTION READ ONLY"))
            result = conn.execute(text(sql))
            columns = list(result.keys())
            rows = [[_serialize(v) for v in row] for row in result]
            return columns, rows
        finally:
            trans.rollback()
