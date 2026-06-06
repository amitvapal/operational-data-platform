"""Question-level intent guard.

Runs *before* ``generate_sql``. If the user's natural-language question itself
contains destructive/admin verbs, we reject the request outright — no Claude
call, no SQL execution. This is the first line of defense; ``guard.py`` is the
second (against a model that produces unsafe SQL from a safe-looking question).

Matching is case-insensitive with word boundaries, so:
  - "delete all customers"  -> rejected (matches "delete")
  - "drop table customers"  -> rejected (matches "drop")
  - "update customers"      -> rejected (matches "update")
  - "insert into orders"    -> rejected (matches "insert")
  - "customers created last week" -> ALLOWED ("created" != "create")
  - "deleted_at sort order"       -> ALLOWED ("deleted" != "delete")
"""
from __future__ import annotations

import re


# Verbs that signal write / DDL / admin intent at the natural-language level.
# Word-boundary matching keeps derived forms (created, deleted, updated) and
# column names (created_at, deleted_at) from triggering false positives.
_UNSAFE_KEYWORDS: tuple[str, ...] = (
    "delete",
    "drop",
    "truncate",
    "update",
    "insert",
    "alter",
    "create",
    "grant",
    "revoke",
)

_UNSAFE_RE = re.compile(
    r"\b(" + "|".join(_UNSAFE_KEYWORDS) + r")\b",
    re.IGNORECASE,
)


class UnsafeIntentError(ValueError):
    """Raised when a natural-language question contains destructive intent."""


def is_safe_question(question: str) -> bool:
    """Return True iff ``question`` is free of destructive/admin verbs."""
    if not question:
        return True
    return _UNSAFE_RE.search(question) is None


def reject_unsafe_intent(question: str) -> None:
    """Raise ``UnsafeIntentError`` if ``question`` looks destructive."""
    if not is_safe_question(question):
        raise UnsafeIntentError("Rejected unsafe query intent")
