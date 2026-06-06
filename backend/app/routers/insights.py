"""POST /api/insights/overview — canned cross-source dashboard summary.

Runs three deterministic queries that touch all three canonical tables
(customers, orders, tickets) and asks Claude to synthesise one combined
operational headline across them. Designed to load on page-open without any
user input — the React dashboard fires this on mount.

The endpoint is best-effort end-to-end: any individual query that fails is
returned with an `error` in its section and the others still run; the
combined `summary` is generated from whichever sections have data, and is
left as `null` if summarisation itself fails.
"""
from __future__ import annotations

from typing import Any

from fastapi import APIRouter
from pydantic import BaseModel

from ..insights.generate import summarize_overview
from ..nlquery.guard import SqlGuardError, validate_sql
from ..nlquery.run import execute_readonly
from ..schemas import Insight

router = APIRouter(prefix="/insights", tags=["insights"])


# Hand-written queries. Each is a valid PostgreSQL SELECT; they still pass
# through validate_sql below as defense-in-depth (and to get the trailing
# LIMIT enforcement for free).
_CANNED_QUERIES: list[dict[str, str]] = [
    {
        "name": "high_value_customers",
        "question": "Top 5 customers by total order value",
        "sql": (
            "SELECT c.email, c.company, "
            "ROUND(SUM(o.amount)::numeric, 2) AS total_spent, "
            "COUNT(o.id) AS order_count "
            "FROM customers c "
            "JOIN orders o ON o.customer_id = c.id "
            "GROUP BY c.id, c.email, c.company "
            "ORDER BY total_spent DESC "
            "LIMIT 5"
        ),
    },
    {
        "name": "open_ticket_load",
        "question": "Open tickets by priority",
        "sql": (
            "SELECT priority, COUNT(*) AS open_count "
            "FROM tickets "
            "WHERE status = 'open' "
            "GROUP BY priority "
            "ORDER BY open_count DESC "
            "LIMIT 200"
        ),
    },
    {
        "name": "revenue_by_status",
        "question": "Order revenue and count by status",
        "sql": (
            "SELECT status, COUNT(*) AS order_count, "
            "ROUND(SUM(amount)::numeric, 2) AS total_amount "
            "FROM orders "
            "GROUP BY status "
            "ORDER BY total_amount DESC NULLS LAST "
            "LIMIT 200"
        ),
    },
]


class OverviewSection(BaseModel):
    name: str
    question: str
    sql: str
    columns: list[str] = []
    rows: list[list[Any]] = []
    error: str | None = None


class OverviewResponse(BaseModel):
    sections: list[OverviewSection]
    summary: Insight | None = None


def _run_one(spec: dict[str, str]) -> OverviewSection:
    """Execute one canned query, returning a section even on failure."""
    base = {"name": spec["name"], "question": spec["question"], "sql": spec["sql"]}
    try:
        validated = validate_sql(spec["sql"])
    except SqlGuardError as e:
        # Canned SQL shouldn't trip the guard — if it does we've regressed.
        return OverviewSection(**base, error=f"canned SQL failed guard: {e}")

    try:
        columns, rows = execute_readonly(validated)
    except Exception as e:
        return OverviewSection(
            **base,
            error=f"query failed: {type(e).__name__}: {e}",
        )

    return OverviewSection(**{**base, "sql": validated}, columns=columns, rows=rows)


@router.post("/overview", response_model=OverviewResponse)
def post_overview() -> OverviewResponse:
    sections = [_run_one(spec) for spec in _CANNED_QUERIES]

    # Synthesise one combined insight from whichever sections returned data.
    populated = [
        {
            "name": s.name,
            "question": s.question,
            "columns": s.columns,
            "rows": s.rows,
        }
        for s in sections
        if s.rows
    ]
    summary: Insight | None = None
    if populated:
        try:
            summary = Insight(**summarize_overview(populated))
        except Exception:
            summary = None

    return OverviewResponse(sections=sections, summary=summary)
