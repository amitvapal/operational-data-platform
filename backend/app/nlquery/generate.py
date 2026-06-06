"""NL question -> SQL via the Anthropic API.

The system prompt (schema + rules + examples) is stable across requests, so
it's marked with ``cache_control: ephemeral`` — repeated queries reuse the
cached prefix on the API side. The user question is the only volatile bit
and lives in the messages array.

We instruct the model to emit ONLY SQL, no fences. The model usually obliges,
but ``_strip_fences`` is a defensive fallback for the occasional ```sql ... ```
wrapper. The SQL guard (``guard.py``) is the real safety net — this function
just has to hand back a SELECT-shaped string.
"""
from __future__ import annotations

import re

from anthropic import Anthropic

from ..config import settings
from .schema import SCHEMA_DESCRIPTION


# User specified this model ID exactly in the task spec. It's the dated
# Sonnet 4.0 alias (deprecated, retires 2026-06-15 — see model migration
# guide). Swap to claude-sonnet-4-6 when convenient.
_MODEL = "claude-sonnet-4-20250514"


# Match an optional ```sql fence or a bare ``` fence around the answer.
_FENCE_RE = re.compile(
    r"```(?:sql|postgresql|postgres)?\s*\n?(.*?)\n?\s*```",
    re.DOTALL | re.IGNORECASE,
)


def _strip_fences(text: str) -> str:
    """Pull SQL out of a ```...``` block if present, else return as-is."""
    m = _FENCE_RE.search(text)
    if m:
        return m.group(1).strip()
    return text.strip()


def _client() -> Anthropic:
    if not settings.ANTHROPIC_API_KEY:
        raise RuntimeError(
            "ANTHROPIC_API_KEY is not set — cannot generate SQL. "
            "Set it in your environment or .env file."
        )
    return Anthropic(api_key=settings.ANTHROPIC_API_KEY)


def generate_sql(question: str) -> str:
    """Ask Claude to translate ``question`` into a single PostgreSQL SELECT.

    Returns the SQL string with any markdown fences stripped. No validation
    is performed here — the returned string still needs ``validate_sql``
    before it touches the database.
    """
    client = _client()

    response = client.messages.create(
        model=_MODEL,
        max_tokens=1024,
        temperature=0,
        # System prompt is large and stable across requests — cache it.
        # (Caches activate at ~1024 tokens for Sonnet; below that the
        # cache_control marker is a no-op, but harmless.)
        system=[
            {
                "type": "text",
                "text": SCHEMA_DESCRIPTION,
                "cache_control": {"type": "ephemeral"},
            }
        ],
        messages=[{"role": "user", "content": question}],
    )

    parts = [b.text for b in response.content if b.type == "text"]
    return _strip_fences("".join(parts))
