"""Claude-generated operational summaries grounded in query results.

Both entry points return the same canonical dict shape::

    {
        "headline": str,            # one-sentence top-line
        "observations": [str, ...], # 2-3 supporting points
        "suggested_action": str,    # one-sentence operational next step
    }

- ``summarize(question, columns, rows)`` summarises a single result set.
- ``summarize_overview(sections)`` synthesises one combined insight across
  multiple result sets (used by the dashboard overview endpoint).

The model is instructed to return ONLY JSON. Real-world models sometimes wrap
output in ```json fences or add a stray prefix — ``_extract_json`` is the
defensive parse that handles that. On any failure, the caller gets an
``InsightError`` and is expected to fall back to ``insight: null``.
"""
from __future__ import annotations

import json
import re
from typing import Any

from anthropic import Anthropic

from ..config import settings


# Same model used by the NL→SQL generator — see backend/app/nlquery/generate.py
# for the deprecation note (claude-sonnet-4-20250514 retires 2026-06-15).
_MODEL = "claude-sonnet-4-20250514"

# Token-control cap. Rows beyond this are dropped from the prompt and the
# truncation is disclosed to the model so it doesn't extrapolate.
_MAX_ROWS = 50


class InsightError(RuntimeError):
    """Raised when insight generation or parsing fails."""


# ---------------------------------------------------------------------------
# Prompt fragments

_RULES = """\
You are an operational analyst summarising query results for a non-technical
decision-maker. Output ONE JSON object with EXACTLY these three keys:

  - "headline": a single sentence stating the most important takeaway.
  - "observations": an array of 2-3 short strings, each a supporting
    observation grounded in the rows below.
  - "suggested_action": a single sentence proposing one concrete operational
    next step a decision-maker could take this week.

HARD RULES
  - Every number you cite MUST appear in the rows below. Do not invent,
    extrapolate, or round to a different value.
  - If the rows are too sparse to support a confident insight, say so in the
    headline and keep observations short and factual.
  - Output ONLY the JSON object — no prose before or after, no markdown
    fences, no comments, no trailing commas.
  - Do not add any keys beyond headline / observations / suggested_action.\
"""

_SYSTEM_SINGLE = _RULES

_SYSTEM_OVERVIEW = (
    _RULES
    + "\n\nYou will be given the results of MULTIPLE queries. Synthesise ONE "
    "combined insight that connects them — e.g. tie revenue to ticket load, "
    "or call out the same customer/company appearing in more than one set.\n"
    "Cite numbers from any of the sections; do not mix sections' numbers up."
)


# ---------------------------------------------------------------------------
# Row → prompt formatting


def _cell(value: Any) -> str:
    """Render one cell, neutralising markdown table breakers."""
    if value is None:
        return "NULL"
    s = str(value)
    return s.replace("|", "\\|").replace("\n", " ").replace("\r", " ")


def _format_rows(columns: list[str], rows: list[list[Any]]) -> str:
    """Render rows as a compact markdown table, capped at _MAX_ROWS."""
    if not columns:
        return "(no columns)"
    head = "| " + " | ".join(columns) + " |"
    sep = "|" + "|".join(["---"] * len(columns)) + "|"
    body = [
        "| " + " | ".join(_cell(v) for v in row) + " |"
        for row in rows[:_MAX_ROWS]
    ]
    table = "\n".join([head, sep, *body])
    if len(rows) > _MAX_ROWS:
        table += (
            f"\n\n(Showing first {_MAX_ROWS} of {len(rows)} rows; "
            "do not assume anything about rows beyond row "
            f"{_MAX_ROWS}.)"
        )
    return table


# ---------------------------------------------------------------------------
# Defensive JSON parsing

_FENCE_RE = re.compile(
    r"^\s*```(?:json)?\s*\n?(.*?)\n?\s*```\s*$",
    re.DOTALL | re.IGNORECASE,
)
_OBJECT_RE = re.compile(r"\{.*\}", re.DOTALL)


def _extract_json(text: str) -> dict:
    """Parse ``text`` into a dict, surviving fences or surrounding prose."""
    if not text or not text.strip():
        raise InsightError("model returned empty output")

    s = text.strip()

    # 1. Strip ```json ... ``` fences if present.
    fence = _FENCE_RE.match(s)
    if fence:
        s = fence.group(1).strip()

    # 2. Try a direct parse.
    try:
        parsed = json.loads(s)
    except json.JSONDecodeError:
        # 3. Last resort: pull the first {...} block out of the string.
        m = _OBJECT_RE.search(s)
        if not m:
            raise InsightError(f"no JSON object in model output: {s[:200]!r}")
        try:
            parsed = json.loads(m.group(0))
        except json.JSONDecodeError as e:
            raise InsightError(
                f"could not parse JSON: {e} — output was {s[:200]!r}"
            ) from e

    if not isinstance(parsed, dict):
        raise InsightError(f"model output was not a JSON object: {parsed!r}")
    return parsed


def _coerce(parsed: dict) -> dict:
    """Validate & normalise the canonical insight shape."""
    headline = parsed.get("headline")
    if not isinstance(headline, str) or not headline.strip():
        raise InsightError("missing or empty 'headline'")

    obs_raw = parsed.get("observations")
    if not isinstance(obs_raw, list):
        raise InsightError("'observations' must be a list of strings")
    observations = [o.strip() for o in obs_raw if isinstance(o, str) and o.strip()]
    if not observations:
        raise InsightError("'observations' is empty")
    # Cap at 3 even if the model returned more.
    observations = observations[:3]

    action = parsed.get("suggested_action")
    if not isinstance(action, str) or not action.strip():
        raise InsightError("missing or empty 'suggested_action'")

    return {
        "headline": headline.strip(),
        "observations": observations,
        "suggested_action": action.strip(),
    }


# ---------------------------------------------------------------------------
# Anthropic call helpers


def _client() -> Anthropic:
    if not settings.ANTHROPIC_API_KEY:
        raise InsightError(
            "ANTHROPIC_API_KEY is not set — cannot generate insight"
        )
    return Anthropic(api_key=settings.ANTHROPIC_API_KEY)


def _call(system_prompt: str, user_prompt: str) -> dict:
    response = _client().messages.create(
        model=_MODEL,
        max_tokens=1024,
        temperature=0,
        # Stable system prompt → cache it. Below Sonnet's 1024-token cache
        # threshold the marker is a no-op, but harmless.
        system=[
            {
                "type": "text",
                "text": system_prompt,
                "cache_control": {"type": "ephemeral"},
            }
        ],
        messages=[{"role": "user", "content": user_prompt}],
    )
    text = "".join(b.text for b in response.content if b.type == "text")
    return _coerce(_extract_json(text))


# ---------------------------------------------------------------------------
# Public entry points


def summarize(
    question: str,
    columns: list[str],
    rows: list[list[Any]],
) -> dict:
    """Generate an insight for a single query result.

    Raises ``InsightError`` on failure — callers should treat that as
    "skip the insight, return rows as-is".
    """
    if not rows:
        raise InsightError("no rows to summarise")
    table = _format_rows(columns, rows)
    user_prompt = (
        f"Question: {question.strip()}\n\n"
        f"Result rows:\n\n{table}\n\n"
        "Return ONLY the JSON object."
    )
    return _call(_SYSTEM_SINGLE, user_prompt)


def summarize_overview(sections: list[dict]) -> dict:
    """Generate ONE combined insight across multiple query results.

    ``sections`` is a list of ``{name, question, columns, rows}`` dicts.
    Sections with empty ``rows`` are dropped before prompting.
    """
    populated = [s for s in sections if s.get("rows")]
    if not populated:
        raise InsightError("no sections with data to summarise")

    parts: list[str] = []
    for s in populated:
        header = f"### {s['name']}\nQuestion: {s.get('question', '').strip()}"
        table = _format_rows(s.get("columns") or [], s.get("rows") or [])
        parts.append(f"{header}\n\n{table}")
    body = "\n\n---\n\n".join(parts)

    user_prompt = (
        f"You have {len(populated)} operational queries' results below. "
        "Synthesise ONE combined insight across all of them.\n\n"
        f"{body}\n\nReturn ONLY the JSON object."
    )
    return _call(_SYSTEM_OVERVIEW, user_prompt)
