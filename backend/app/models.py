"""Canonical relational model — every source normalizes into these tables.

`Customer.email` is the dedup key; `Order`/`Ticket` join to `Customer` via the
resolver (see app.ingest.resolve). Every write is attributed to a `Source` row
and an `IngestionRun` row for auditability.
"""
from __future__ import annotations

import enum
from datetime import datetime

from sqlalchemy import (
    DateTime,
    Enum as SAEnum,
    ForeignKey,
    Numeric,
    String,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from .db import Base


class SourceKind(str, enum.Enum):
    CSV = "csv"
    REST = "rest"


class Source(Base):
    __tablename__ = "sources"

    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(200), unique=True)
    kind: Mapped[SourceKind] = mapped_column(SAEnum(SourceKind, name="source_kind"))
    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow)


class Customer(Base):
    __tablename__ = "customers"

    id: Mapped[int] = mapped_column(primary_key=True)
    # Stored lowercased — resolution is case-insensitive (see resolve_customer).
    email: Mapped[str] = mapped_column(String(320), unique=True, index=True)
    full_name: Mapped[str | None] = mapped_column(String(200))
    company: Mapped[str | None] = mapped_column(String(200))
    first_seen_source_id: Mapped[int | None] = mapped_column(ForeignKey("sources.id"))
    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow)

    first_seen_source: Mapped[Source | None] = relationship("Source")


class Order(Base):
    __tablename__ = "orders"

    id: Mapped[int] = mapped_column(primary_key=True)
    external_id: Mapped[str | None] = mapped_column(String(200), index=True)
    customer_id: Mapped[int | None] = mapped_column(ForeignKey("customers.id"))
    amount: Mapped[float | None] = mapped_column(Numeric(12, 2))
    status: Mapped[str | None] = mapped_column(String(50))
    ordered_at: Mapped[datetime | None] = mapped_column(DateTime)
    source_id: Mapped[int] = mapped_column(ForeignKey("sources.id"))

    customer: Mapped[Customer | None] = relationship("Customer")
    source: Mapped[Source] = relationship("Source")


class Ticket(Base):
    __tablename__ = "tickets"

    id: Mapped[int] = mapped_column(primary_key=True)
    external_id: Mapped[str | None] = mapped_column(String(200), index=True)
    customer_id: Mapped[int | None] = mapped_column(ForeignKey("customers.id"))
    subject: Mapped[str | None] = mapped_column(String(500))
    status: Mapped[str | None] = mapped_column(String(50))
    priority: Mapped[str | None] = mapped_column(String(50))
    opened_at: Mapped[datetime | None] = mapped_column(DateTime)
    source_id: Mapped[int] = mapped_column(ForeignKey("sources.id"))

    customer: Mapped[Customer | None] = relationship("Customer")
    source: Mapped[Source] = relationship("Source")


class IngestionRun(Base):
    __tablename__ = "ingestion_runs"

    id: Mapped[int] = mapped_column(primary_key=True)
    source_id: Mapped[int] = mapped_column(ForeignKey("sources.id"))
    rows_read: Mapped[int] = mapped_column(default=0)
    rows_written: Mapped[int] = mapped_column(default=0)
    customers_matched: Mapped[int] = mapped_column(default=0)
    customers_created: Mapped[int] = mapped_column(default=0)
    started_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow)
    finished_at: Mapped[datetime | None] = mapped_column(DateTime)
    # "running" | "ok" | "failed"
    status: Mapped[str] = mapped_column(String(20), default="running")

    source: Mapped[Source] = relationship("Source")
