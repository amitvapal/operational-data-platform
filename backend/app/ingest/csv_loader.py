"""CSV ingestion: parse → map → resolve → write → record run."""
from __future__ import annotations

import io
from datetime import datetime
from typing import Any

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
from .mapping import CanonicalEntity, get_mapping
from .resolve import resolve_customer


# Plain-dict shape returned by ingest_csv. Documented here so the caller
# (router, seed script, tests) never has to touch the ORM instance.
IngestionSummary = dict[str, Any]


def _run_summary(run: IngestionRun) -> IngestionSummary:
    """Snapshot the IngestionRun's fields into a plain dict.

    Must be called while ``run`` is still attached to an open session — the
    attribute reads below may trigger a refresh from the DB (SQLAlchemy
    expires instances on commit by default). Once we return, the dict's
    values are plain Python and survive session close / detach.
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


def _get_or_create_source(session: Session, name: str, kind: SourceKind) -> Source:
    existing = session.execute(
        select(Source).where(Source.name == name)
    ).scalar_one_or_none()
    if existing is not None:
        return existing
    src = Source(name=name, kind=kind)
    session.add(src)
    session.flush()
    return src


def _clean(value):
    """Normalize pandas cell to a Python value or None."""
    if value is None:
        return None
    # pandas uses NaN for missing values; isna handles NaN/NaT/None uniformly.
    try:
        if pd.isna(value):
            return None
    except (TypeError, ValueError):
        pass
    if isinstance(value, str):
        v = value.strip()
        return v or None
    return value


def _parse_dt(value):
    if value is None:
        return None
    if isinstance(value, datetime):
        return value
    ts = pd.to_datetime(value, errors="coerce")
    if pd.isna(ts):
        return None
    return ts.to_pydatetime()


def ingest_csv(
    session: Session,
    file_bytes: bytes,
    mapping_name: str,
) -> IngestionSummary:
    """Ingest a CSV into the canonical model and return a plain summary dict.

    The mapping determines which canonical entity is being fed. Customer
    resolution by email runs for every row that has an email — for customer
    ingests this *is* the write; for orders/tickets it just attaches a
    ``customer_id``.

    Returns a plain ``dict`` (see ``_run_summary``) rather than the
    ``IngestionRun`` ORM instance so callers can close their session and
    still read the values — handing out the ORM object causes a
    ``DetachedInstanceError`` the moment the session goes away.
    """
    mapping = get_mapping(mapping_name)
    source = _get_or_create_source(session, mapping.source_name, SourceKind.CSV)
    # Persist the source so it survives a later rollback of the data writes.
    session.commit()

    run = IngestionRun(
        source_id=source.id,
        started_at=datetime.utcnow(),
        status="running",
    )
    session.add(run)
    session.commit()  # persist the run row up-front for auditability

    try:
        df = pd.read_csv(io.BytesIO(file_bytes))
        df = df.rename(columns=mapping.field_map)
        run.rows_read = int(len(df))

        matched = 0
        created = 0
        written = 0

        for _, raw in df.iterrows():
            row = {k: _clean(v) for k, v in raw.items()}
            email = row.get("email")
            if not email:
                # No resolution key — skip; counted in rows_read, not written.
                continue

            customer, was_created = resolve_customer(
                session,
                email=email,
                full_name=row.get("full_name"),
                company=row.get("company"),
                source_id=source.id,
            )
            if was_created:
                created += 1
            else:
                matched += 1

            if mapping.entity == CanonicalEntity.CUSTOMER:
                # resolve_customer was the write itself.
                written += 1
            elif mapping.entity == CanonicalEntity.ORDER:
                session.add(
                    Order(
                        external_id=row.get("external_id"),
                        customer_id=customer.id,
                        amount=row.get("amount"),
                        status=row.get("status"),
                        ordered_at=_parse_dt(row.get("ordered_at")),
                        source_id=source.id,
                    )
                )
                written += 1
            elif mapping.entity == CanonicalEntity.TICKET:
                session.add(
                    Ticket(
                        external_id=row.get("external_id"),
                        customer_id=customer.id,
                        subject=row.get("subject"),
                        status=row.get("status"),
                        priority=row.get("priority"),
                        opened_at=_parse_dt(row.get("opened_at")),
                        source_id=source.id,
                    )
                )
                written += 1

        run.rows_written = written
        run.customers_matched = matched
        run.customers_created = created
        run.finished_at = datetime.utcnow()
        run.status = "ok"
        session.commit()
    except Exception:
        # Roll back any partial entity writes, then record the failed run in
        # a fresh transaction so the audit trail survives.
        session.rollback()
        run.status = "failed"
        run.finished_at = datetime.utcnow()
        session.commit()
        raise

    # Build the summary while the session is still open; the returned dict
    # has only plain Python values, so it stays usable after session close.
    return _run_summary(run)
