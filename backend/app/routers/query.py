"""POST /api/query — natural-language → SQL → executed against the warehouse.

Always returns the generated SQL in the response (even on failure) so the UI
can show the user exactly what was attempted. Errors at every stage map to a
structured ``error`` field rather than HTTP exceptions — the frontend wants to
display "couldn't run that, try rephrasing" with the SQL still visible.
"""
from __future__ import annotations

from typing import Any

from fastapi import APIRouter
from pydantic import BaseModel, Field

from ..insights.generate import summarize
from ..nlquery.generate import generate_sql
from ..nlquery.guard import SqlGuardError, validate_sql
from ..nlquery.intent import UnsafeIntentError, reject_unsafe_intent
from ..nlquery.run import execute_readonly
from ..schemas import Insight

router = APIRouter(prefix="/query", tags=["query"])


class QueryRequest(BaseModel):
    question: str = Field(..., description="Natural-language question.")


class QueryResponse(BaseModel):
    question: str
    sql: str | None = None
    columns: list[str] | None = None
    rows: list[list[Any]] | None = None
    error: str | None = None
    insight: Insight | None = None


@router.post("", response_model=QueryResponse)
def post_query(body: QueryRequest) -> QueryResponse:
    question = body.question.strip()
    if not question:
        return QueryResponse(question=body.question, error="question is empty")

    # 0. Hard intent rejection — runs BEFORE generate_sql / validate_sql /
    #    execute_readonly. If the question itself names a destructive verb,
    #    short-circuit immediately: no Claude call, no DB session, no SQL.
    try:
        reject_unsafe_intent(question)
    except UnsafeIntentError:
        return QueryResponse(
            question=question,
            sql=None,
            columns=[],
            rows=[],
            error="Rejected unsafe query intent",
        )

    # 1. Generate. Failures here mean the API call itself broke (no key,
    #    network error, model refusal).
    try:
        raw_sql = generate_sql(question)
    except Exception as e:
        return QueryResponse(
            question=question,
            error=f"could not generate SQL: {type(e).__name__}: {e}",
        )

    # 2. Validate. The raw SQL is included in the response either way so
    #    the user can see what the model produced even if we rejected it.
    try:
        sql = validate_sql(raw_sql)
    except SqlGuardError as e:
        return QueryResponse(
            question=question,
            sql=raw_sql,
            error=f"unsafe SQL rejected: {e}",
        )

    # 3. Execute read-only. Surface DB errors as structured errors — the
    #    UI shows the SQL plus a "try rephrasing" hint.
    try:
        columns, rows = execute_readonly(sql)
    except Exception as e:
        return QueryResponse(
            question=question,
            sql=sql,
            error=f"couldn't run that, try rephrasing ({type(e).__name__}: {e})",
        )

    # 4. Best-effort insight. Skipped on empty results; never fails the
    #    request — if summarisation breaks, the rows still come back with
    #    `insight: null` and the UI just hides the insight panel.
    insight: Insight | None = None
    if rows:
        try:
            insight = Insight(**summarize(question, columns, rows))
        except Exception:
            insight = None

    return QueryResponse(
        question=question,
        sql=sql,
        columns=columns,
        rows=rows,
        insight=insight,
    )
