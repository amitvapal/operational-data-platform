"""Seed the database with the full integrated dataset.

A full seed = CRM CSV + Orders API + Support Tickets API, leaving the DB in
a state where the canonical model spans all three sources and dedup has
already collapsed the heterogeneous email columns onto a single Customer
table.

Run from the ``backend/`` directory::

    python -m app.seed.seed

The REST half of the seed talks to this app's own mock endpoints. Rather
than require ``uvicorn`` to be running separately, it uses httpx with an
``ASGITransport`` — real HTTP semantics, executed in-process. The same
``ingest_rest`` function powers the live ``POST /api/ingest/rest`` endpoint;
only the transport differs.
"""
from __future__ import annotations

import asyncio
from pathlib import Path

from httpx import ASGITransport, AsyncClient
from sqlalchemy import func, select

from app import models  # noqa: F401 — register tables on Base.metadata
from app.db import Base, SessionLocal, engine
from app.ingest.csv_loader import ingest_csv
from app.ingest.mapping import CanonicalEntity
from app.ingest.rest_loader import ingest_rest
from app.models import Customer, Order, Ticket


def _seed_csv() -> dict:
    csv_path = Path(__file__).parent / "customers.csv"
    file_bytes = csv_path.read_bytes()
    with SessionLocal() as session:
        return ingest_csv(session, file_bytes, mapping_name="crm_export")


async def _seed_rest() -> tuple[dict, dict]:
    # Import here so SQLAlchemy's metadata is fully populated before the
    # FastAPI app is constructed.
    from app.main import app

    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://seed") as client:
        with SessionLocal() as session:
            orders = await ingest_rest(
                session,
                base_url="http://seed",
                path="/api/mock/orders",
                mapping_name="orders_api",
                entity=CanonicalEntity.ORDER,
                source_name="Orders API",
                client=client,
            )
        with SessionLocal() as session:
            tickets = await ingest_rest(
                session,
                base_url="http://seed",
                path="/api/mock/tickets",
                mapping_name="tickets_api",
                entity=CanonicalEntity.TICKET,
                source_name="Support Tickets",
                client=client,
            )
    return orders, tickets


def _print_summary(csv_s: dict, orders_s: dict, tickets_s: dict) -> None:
    with SessionLocal() as session:
        total_customers = session.execute(select(func.count(Customer.id))).scalar_one()
        total_orders = session.execute(select(func.count(Order.id))).scalar_one()
        total_tickets = session.execute(select(func.count(Ticket.id))).scalar_one()

    csv_created = csv_s["customers_created"]
    rest_created = orders_s["customers_created"] + tickets_s["customers_created"]

    def line(label: str, s: dict) -> str:
        return (
            f"{label:<16} run #{s['id']:<3} status={s['status']:<6} "
            f"read={s['rows_read']:>4} written={s['rows_written']:>4} "
            f"matched={s['customers_matched']:>3} created={s['customers_created']:>3}"
        )

    print("=" * 78)
    print(line("CRM CSV", csv_s))
    print(line("Orders API", orders_s))
    print(line("Support Tickets", tickets_s))
    print("-" * 78)
    print(f"Total customers : {total_customers}")
    print(
        f"  via CSV       : {csv_created} "
        f"(first-seen source = CRM Export)"
    )
    print(
        f"  via REST      : {rest_created} "
        f"(emails new to the CRM, resolved during REST ingest)"
    )
    print(f"Total orders    : {total_orders}")
    print(f"Total tickets   : {total_tickets}")
    print("=" * 78)


async def _main_async() -> None:
    Base.metadata.create_all(engine)
    csv_summary = _seed_csv()
    orders_summary, tickets_summary = await _seed_rest()
    _print_summary(csv_summary, orders_summary, tickets_summary)


def main() -> None:
    asyncio.run(_main_async())


if __name__ == "__main__":
    main()
