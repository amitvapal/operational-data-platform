"""Declarative source → canonical field mappings.

Each `SourceMapping` says (a) which canonical entity the source feeds and
(b) how its raw field names translate to canonical field names. This is the
mechanism that makes "heterogeneous" real: the CRM CSV calls it `Email`, the
orders API calls it `customer_email`, both map to the canonical `email` key
used for customer resolution.
"""
from __future__ import annotations

from dataclasses import dataclass
from enum import Enum


class CanonicalEntity(str, Enum):
    CUSTOMER = "customer"
    ORDER = "order"
    TICKET = "ticket"


@dataclass(frozen=True)
class SourceMapping:
    name: str           # mapping identifier (used in API + seed)
    source_name: str    # human-readable Source.name to register in the DB
    entity: CanonicalEntity
    field_map: dict     # {raw_field: canonical_field}


# Registry of known mappings. New sources are added here, not in the loader.
MAPPINGS: dict[str, SourceMapping] = {
    "crm_export": SourceMapping(
        name="crm_export",
        source_name="CRM Export",
        entity=CanonicalEntity.CUSTOMER,
        field_map={
            "Email": "email",
            "Full Name": "full_name",
            "Company": "company",
        },
    ),
    # Orders feed — raw fields use "customer_email", "total", "state",
    # "placed_on" but they normalize to the same canonical keys the CRM
    # export feeds, so resolve_customer dedupes across sources.
    "orders_api": SourceMapping(
        name="orders_api",
        source_name="Orders API",
        entity=CanonicalEntity.ORDER,
        field_map={
            "order_id": "external_id",
            "customer_email": "email",
            "total": "amount",
            "state": "status",
            "placed_on": "ordered_at",
        },
    ),
    # Support tickets feed — yet another field-name dialect; same canonical
    # destination. Note "email" maps straight through but is still listed
    # explicitly so the mapping is self-describing.
    "tickets_api": SourceMapping(
        name="tickets_api",
        source_name="Support Tickets",
        entity=CanonicalEntity.TICKET,
        field_map={
            "ticket_ref": "external_id",
            "email": "email",
            "title": "subject",
            "ticket_status": "status",
            "urgency": "priority",
            "created": "opened_at",
        },
    ),
}


def get_mapping(name: str) -> SourceMapping:
    try:
        return MAPPINGS[name]
    except KeyError as e:
        raise ValueError(
            f"unknown mapping {name!r}; known: {sorted(MAPPINGS)}"
        ) from e
