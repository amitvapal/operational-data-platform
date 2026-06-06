"""REST ingestion via httpx — same canonical model + dedup as CSV.

The loader fetches a JSON array over real HTTP, applies the source mapping
(PR 2), and reuses ``resolve_customer`` so a customer ingested via CSV is
the same canonical row a REST-ingested order/ticket attaches to.
"""
from __future__ import annotations

from datetime import datetime

import httpx
from sqlalchemy.orm import Session

from ..models import SourceKind
from .mapping import CanonicalEntity, get_mapping
from .pipeline import (
    IngestionSummary,
    consume_rows,
    get_or_create_source,
    run_summary,
    start_run,
)


async def _fetch_json(client: httpx.AsyncClient, url: str) -> list[dict]:
    resp = await client.get(url)
    resp.raise_for_status()
    data = resp.json()
    if not isinstance(data, list):
        raise ValueError(
            f"expected JSON array from {url}, got {type(data).__name__}"
        )
    return data


async def ingest_rest(
    session: Session,
    base_url: str,
    path: str,
    mapping_name: str,
    entity: CanonicalEntity,
    *,
    source_name: str | None = None,
    client: httpx.AsyncClient | None = None,
) -> IngestionSummary:
    """Ingest a REST endpoint and return a plain summary dict.

    ``base_url`` + ``path`` are joined and fetched over HTTP. ``mapping_name``
    selects the field translation; ``entity`` says whether to write Orders or
    Tickets (Customer-only REST ingest is allowed but typically unused).

    ``source_name`` defaults to ``mapping.source_name`` — pass it explicitly
    when the same mapping serves more than one physical endpoint.

    ``client`` lets callers inject a pre-configured httpx client (e.g. the
    seed script uses ``ASGITransport`` to call this app in-process without a
    running uvicorn). Defaults to a fresh client with a 30s timeout.
    """
    mapping = get_mapping(mapping_name)
    final_source_name = source_name or mapping.source_name
    source = get_or_create_source(session, final_source_name, SourceKind.REST)
    session.commit()

    run = start_run(session, source)
    url = base_url.rstrip("/") + "/" + path.lstrip("/")

    try:
        if client is None:
            async with httpx.AsyncClient(timeout=30.0) as owned:
                data = await _fetch_json(owned, url)
        else:
            data = await _fetch_json(client, url)

        run.rows_read = len(data)
        consume_rows(
            session,
            run,
            raw_rows=iter(data),
            mapping=mapping,
            entity=entity,
            source_id=source.id,
        )

        run.finished_at = datetime.utcnow()
        run.status = "ok"
        session.commit()
    except Exception:
        session.rollback()
        run.status = "failed"
        run.finished_at = datetime.utcnow()
        session.commit()
        raise

    return run_summary(run)
