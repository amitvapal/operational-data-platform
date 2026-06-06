"""Shared ingest pipeline helpers used by both csv_loader and rest_loader.

The two loaders only differ in how they obtain raw rows (CSV parse vs HTTP
GET). The mapping → resolve → write → IngestionRun bookkeeping is identical
and lives here so dedup behaves the same across CSV and REST.
"""
from __future__ import annotations

from datetime import datetime
from typing import Any, Iterable

import pandas as pd
from sqlalchemy import select
from sqlalchemy.orm import Session

from ..models import (
    IngestionRun,
    Order,
    Source,
    SourceKind,
    Ticket,
)
from .mapping import CanonicalEntity, SourceMapping
from .resolve import resolve_customer


# Plain-dict shape returned by ingest_csv / ingest_rest. Documented here so
# callers (router, seed script, tests) never have to touch ORM instances
# after the session closes (avoids DetachedInstanceError).
IngestionSummary = dict[str, Any]


def run_summary(run: IngestionRun) -> IngestionSummary:
    """Snapshot the IngestionRun's fields into a plain dict.

    Must be called while ``run`` is still attached to an open session.
    """
    return {
        "id": run.id,
        "source_id": run.source_id,
        "rows_read": run.rows_read,
        "rows_written": run.rows_written,
        "customers_matched": run.customers_matched,
        "customers_created": run.customers_created,
        "started_at": run.started_at,
        "finished_at": run.finished_at,
        "status": run.status,
    }


def clean(value: Any) -> Any:
    """Normalize a pandas/JSON cell to a Python value or None."""
    if value is None:
        return None
    try:
        if pd.isna(value):
            return None
    except (TypeError, ValueError):
        pass
    if isinstance(value, str):
        v = value.strip()
        return v or None
    return value


def parse_dt(value: Any) -> datetime | None:
    if value is None:
        return None
    if isinstance(value, datetime):
        return value
    ts = pd.to_datetime(value, errors="coerce")
    if pd.isna(ts):
        return None
    return ts.to_pydatetime()


def get_or_create_source(session: Session, name: str, kind: SourceKind) -> Source:
    existing = session.execute(
        select(Source).where(Source.name == name)
    ).scalar_one_or_none()
    if existing is not None:
        return existing
    src = Source(name=name, kind=kind)
    session.add(src)
    session.flush()
    return src


def apply_mapping(raw_row: dict, mapping: SourceMapping) -> dict:
    """Translate raw field names to canonical field names + clean values."""
    out: dict[str, Any] = {}
    for raw_field, canonical_field in mapping.field_map.items():
        if raw_field in raw_row:
            out[canonical_field] = clean(raw_row[raw_field])
    return out


def process_row(
    session: Session,
    raw_row: dict,
    mapping: SourceMapping,
    entity: CanonicalEntity,
    source_id: int,
) -> tuple[str | None, bool]:
    """Apply mapping, resolve the customer, optionally insert Order/Ticket.

    Returns ``(outcome, wrote)`` where ``outcome`` is ``"created"`` or
    ``"matched"`` when a customer was resolved, else ``None``. ``wrote`` is
    True iff an entity row (or, for CUSTOMER ingests, a customer) was
    persisted for this raw row.
    """
    row = apply_mapping(raw_row, mapping)
    email = row.get("email")
    if not email:
        return None, False

    customer, was_created = resolve_customer(
        session,
        email=email,
        full_name=row.get("full_name"),
        company=row.get("company"),
        source_id=source_id,
    )
    outcome = "created" if was_created else "matched"

    if entity == CanonicalEntity.ORDER:
        session.add(
            Order(
                external_id=row.get("external_id"),
                customer_id=customer.id,
                amount=row.get("amount"),
                status=row.get("status"),
                ordered_at=parse_dt(row.get("ordered_at")),
                source_id=source_id,
            )
        )
    elif entity == CanonicalEntity.TICKET:
        session.add(
            Ticket(
                external_id=row.get("external_id"),
                customer_id=customer.id,
                subject=row.get("subject"),
                status=row.get("status"),
                priority=row.get("priority"),
                opened_at=parse_dt(row.get("opened_at")),
                source_id=source_id,
            )
        )
    # CUSTOMER: resolve_customer was the write itself.

    return outcome, True


def start_run(session: Session, source: Source) -> IngestionRun:
    """Insert an IngestionRun in ``running`` state and commit immediately.

    Committing up-front means a hard crash mid-ingest still leaves an audit
    trail; the loader's exception handler updates the status to ``failed``.
    """
    run = IngestionRun(
        source_id=source.id,
        started_at=datetime.utcnow(),
        status="running",
    )
    session.add(run)
    session.commit()
    return run


def consume_rows(
    session: Session,
    run: IngestionRun,
    raw_rows: Iterable[dict],
    mapping: SourceMapping,
    entity: CanonicalEntity,
    source_id: int,
) -> None:
    """Iterate raw rows, dispatching through process_row and updating counts.

    Caller is responsible for setting ``run.rows_read`` and committing.
    """
    matched = created = written = 0
    for raw in raw_rows:
        outcome, wrote = process_row(session, raw, mapping, entity, source_id)
        if wrote:
            written += 1
            if outcome == "created":
                created += 1
            elif outcome == "matched":
                matched += 1
    run.rows_written = written
    run.customers_matched = matched
    run.customers_created = created
