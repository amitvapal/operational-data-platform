"""CSV ingestion: parse → map → resolve → write → record run."""
from __future__ import annotations

import io
from datetime import datetime

import pandas as pd
from sqlalchemy.orm import Session

from ..models import SourceKind
from .mapping import get_mapping
from .pipeline import (
    IngestionSummary,
    consume_rows,
    get_or_create_source,
    run_summary,
    start_run,
)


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

    Returns a plain ``dict`` (see ``pipeline.run_summary``) rather than the
    ``IngestionRun`` ORM instance so callers can close their session and
    still read the values.
    """
    mapping = get_mapping(mapping_name)
    source = get_or_create_source(session, mapping.source_name, SourceKind.CSV)
    # Persist the source so it survives a later rollback of the data writes.
    session.commit()

    run = start_run(session, source)

    try:
        df = pd.read_csv(io.BytesIO(file_bytes))
        run.rows_read = int(len(df))

        # iterrows yields (idx, Series); convert each Series to a plain dict
        # so the shared pipeline can rename via the mapping. We *don't*
        # pre-rename the DataFrame because pipeline.apply_mapping does that.
        raw_rows = (dict(row) for _, row in df.iterrows())
        consume_rows(
            session,
            run,
            raw_rows=raw_rows,
            mapping=mapping,
            entity=mapping.entity,
            source_id=source.id,
        )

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

    return run_summary(run)
