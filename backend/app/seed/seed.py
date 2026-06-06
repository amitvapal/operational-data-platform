"""Seed the database by ingesting the bundled CRM customers CSV.

Run from the ``backend/`` directory (or any cwd where ``app`` is importable)::

    python -m app.seed.seed

It's idempotent — re-running just re-resolves all customers (matched count
goes up, created count stays at 0 after the first run).
"""
from __future__ import annotations

from pathlib import Path

from app import models  # noqa: F401 — register tables on Base.metadata
from app.db import Base, SessionLocal, engine
from app.ingest.csv_loader import ingest_csv


def main() -> None:
    Base.metadata.create_all(engine)

    csv_path = Path(__file__).parent / "customers.csv"
    file_bytes = csv_path.read_bytes()

    with SessionLocal() as session:
        # ingest_csv returns a plain dict snapshot of the IngestionRun, so we
        # can safely use it after the session is closed by the with-block.
        summary = ingest_csv(session, file_bytes, mapping_name="crm_export")

    print(
        f"Ingestion run #{summary['id']} (source_id={summary['source_id']}) "
        f"status={summary['status']} "
        f"read={summary['rows_read']} written={summary['rows_written']} "
        f"matched={summary['customers_matched']} "
        f"created={summary['customers_created']}"
    )


if __name__ == "__main__":
    main()
