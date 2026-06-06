"""Pydantic response models for the API."""
from __future__ import annotations

from datetime import datetime

from pydantic import BaseModel, ConfigDict

from .models import SourceKind


class SourceOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    name: str
    kind: SourceKind
    created_at: datetime


class IngestionRunOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    source_id: int
    rows_read: int
    rows_written: int
    customers_matched: int
    customers_created: int
    started_at: datetime
    finished_at: datetime | None
    status: str


class StatsOut(BaseModel):
    customers: int
    orders: int
    tickets: int
    last_ingestion_runs: list[IngestionRunOut]


class Insight(BaseModel):
    """Canonical shape returned by app.insights.generate.summarize*."""

    headline: str
    observations: list[str]
    suggested_action: str
