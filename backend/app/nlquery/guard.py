"""SQL guard: ensure a generated string is a single read-only SELECT.

Defense in depth, not the only defense — ``run.py`` also runs every query
inside a ``SET TRANSACTION READ ONLY`` transaction that is always rolled
back. But the guard rejects clearly bad shapes (multi-statement, DDL/DML,
comment-based injection) before they ever reach the DB, and trims output
to a manageable row count.
"""
from __future__ import annotations

import re


class SqlGuardError(ValueError):
    """Raised when the generated SQL fails validation."""


DEFAULT_ROW_LIMIT = 200


# Word-boundary match (so "creation_date" doesn't trigger CREATE, etc.).
_FORBIDDEN = re.compile(
    r"\b("
    r"INSERT|UPDATE|DELETE|DROP|ALTER|CREATE|TRUNCATE|GRANT|REVOKE|"
    r"EXEC|EXECUTE|MERGE|COPY|VACUUM|CALL|REINDEX|LOCK|REFRESH|INTO"
    r")\b",
    re.IGNORECASE,
)

# Any -- or /* or */ — block all SQL comments. They're not just noise:
# they're a classic mechanism for sneaking past keyword filters.
_COMMENT = re.compile(r"(--|/\*|\*/)")

# Single-quoted string literal, including the SQL '' escape for an embedded
# quote. We strip these before scanning for forbidden keywords / semicolons
# so a literal like "Customer's DROP" doesn't false-positive.
_STRING_LITERAL = re.compile(r"'(?:''|[^'])*'")

# LIMIT n [OFFSET m] at the end of the statement, optional trailing semicolon.
_TRAILING_LIMIT = re.compile(
    r"\blimit\s+(?:\d+|all)(?:\s+offset\s+\d+)?\s*;?\s*$",
    re.IGNORECASE,
)

# First word of the statement, optionally preceded by whitespace and an
# opening paren (for `(SELECT ...) UNION (SELECT ...)` patterns).
_FIRST_WORD = re.compile(r"^\s*\(?\s*(\w+)")


def validate_sql(sql: str) -> str:
    """Validate a SQL string and return a sanitized version.

    Raises ``SqlGuardError`` on any violation: empty input, non-SELECT,
    forbidden keyword, comment, or multi-statement input. Otherwise returns
    the SQL with a trailing ``LIMIT 200`` appended if no LIMIT was present.
    """
    if not sql or not sql.strip():
        raise SqlGuardError("empty SQL")

    cleaned = sql.strip().rstrip(";").strip()
    if not cleaned:
        raise SqlGuardError("empty SQL")

    # 1. No comments anywhere.
    if _COMMENT.search(cleaned):
        raise SqlGuardError("SQL must not contain comments (-- or /* ... */)")

    # Build a string-literal-stripped view for the rest of the checks. This
    # is only used for inspection; the original `cleaned` is what we return.
    naked = _STRING_LITERAL.sub("''", cleaned)

    # 2. No further semicolons (multi-statement attack).
    if ";" in naked:
        raise SqlGuardError("only a single statement is allowed")

    # 3. Must start with SELECT or WITH.
    first_word_match = _FIRST_WORD.match(naked)
    if not first_word_match:
        raise SqlGuardError("could not parse SQL")
    first_word = first_word_match.group(1).upper()
    if first_word not in ("SELECT", "WITH"):
        raise SqlGuardError(
            f"only SELECT statements are allowed (got {first_word})"
        )

    # 4. No write/DDL keywords anywhere.
    bad = _FORBIDDEN.search(naked)
    if bad:
        raise SqlGuardError(f"forbidden keyword: {bad.group(0).upper()}")

    # 5. Enforce a trailing LIMIT if none was supplied.
    if not _TRAILING_LIMIT.search(cleaned):
        cleaned = f"{cleaned} LIMIT {DEFAULT_ROW_LIMIT}"

    return cleaned
