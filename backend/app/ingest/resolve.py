"""Customer dedup: one Customer row per (case-insensitive) email."""
from __future__ import annotations

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from ..models import Customer


def resolve_customer(
    session: Session,
    email: str,
    full_name: str | None = None,
    company: str | None = None,
    source_id: int | None = None,
) -> tuple[Customer, bool]:
    """Find a Customer by case-insensitive email or create one.

    Returns ``(customer, was_created)``. ``was_created=False`` means an
    existing row was reused — this is the dedup that produces the single
    queryable view across heterogeneous sources.
    """
    normalized = email.strip().lower()
    existing = session.execute(
        select(Customer).where(func.lower(Customer.email) == normalized)
    ).scalar_one_or_none()
    if existing is not None:
        return existing, False

    customer = Customer(
        email=normalized,
        full_name=full_name,
        company=company,
        first_seen_source_id=source_id,
    )
    session.add(customer)
    # Flush so customer.id is populated and subsequent rows within the same
    # ingest see this row via the same SELECT above.
    session.flush()
    return customer, True
