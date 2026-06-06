"""Mock "external" REST sources served from this same app.

Keeps the project self-contained: the REST ingestion path fetches over real
HTTP from these endpoints, exercising httpx + mapping + resolve end-to-end
without needing an external API. Field names are intentionally different
from canonical so the mapping layer has work to do.

Data is generated deterministically at import time with seeded RNGs so it's
stable across restarts and reproducible across machines.
"""
from __future__ import annotations

import csv
import random
from datetime import datetime, timedelta
from pathlib import Path

from fastapi import APIRouter

router = APIRouter(prefix="/mock", tags=["mock"])


# --- Email pools ---------------------------------------------------------

_CRM_CSV = Path(__file__).parent.parent / "seed" / "customers.csv"


def _load_crm_emails() -> list[str]:
    emails: list[str] = []
    with open(_CRM_CSV, newline="") as f:
        reader = csv.DictReader(f)
        for row in reader:
            email = (row.get("Email") or "").strip()
            if email:
                emails.append(email)
    return emails


# Customers from the CRM CSV — ~70% of orders/tickets use these so the CRM
# import sees most as "matched" and the REST imports demonstrate resolution
# attaching to existing customers.
CRM_EMAILS: list[str] = _load_crm_emails()

# Emails NOT in the CRM CSV — the remaining ~30%. These will be created by
# resolve_customer during REST ingest, proving dedup creates new customers
# when no match exists.
FRESH_EMAILS: list[str] = [
    "ravi.shah@northwind.com",
    "lia.fox@northwind.com",
    "tim.reed@northwind.com",
    "diane.lopez@spectre.io",
    "mason.cole@spectre.io",
    "priya.singh@bluemoon.co",
    "tom.wells@bluemoon.co",
    "kara.lin@bluemoon.co",
    "noor.ahmed@oakridge.com",
    "ben.gomez@oakridge.com",
    "jules.tran@oakridge.com",
    "sara.malik@nimbus.dev",
    "ari.kapoor@nimbus.dev",
    "max.lee@nimbus.dev",
    "rose.kim@latticeworks.com",
    "owen.day@latticeworks.com",
    "ines.alvarez@latticeworks.com",
    "yusuf.khan@redfern.net",
    "june.park@redfern.net",
    "kelsey.wu@redfern.net",
]


# --- Orders --------------------------------------------------------------

_ORDER_STATES = ["paid", "shipped", "pending", "refunded", "cancelled"]


def _generate_orders(n: int = 120) -> list[dict]:
    rng = random.Random(42)
    out: list[dict] = []
    epoch = datetime(2025, 1, 1)
    for i in range(n):
        pool = CRM_EMAILS if rng.random() < 0.7 else FRESH_EMAILS
        email = rng.choice(pool)
        # Skew amounts so a few customers end up clearly higher-spend.
        total = round(rng.lognormvariate(mu=4.5, sigma=0.9), 2)
        placed_on = epoch + timedelta(
            days=rng.randint(0, 365),
            seconds=rng.randint(0, 86_400),
        )
        out.append(
            {
                "order_id": f"ORD-{10000 + i}",
                "customer_email": email,
                "total": total,
                "state": rng.choice(_ORDER_STATES),
                "placed_on": placed_on.isoformat(),
            }
        )
    return out


ORDERS: list[dict] = _generate_orders()


def _high_spend_emails(orders: list[dict], top_n: int = 8) -> list[str]:
    totals: dict[str, float] = {}
    for o in orders:
        totals[o["customer_email"]] = totals.get(o["customer_email"], 0.0) + o["total"]
    return [
        email
        for email, _ in sorted(totals.items(), key=lambda kv: kv[1], reverse=True)[:top_n]
    ]


_HIGH_SPEND = _high_spend_emails(ORDERS)


# --- Tickets -------------------------------------------------------------

_TICKET_STATUSES = ["open", "in_progress", "resolved", "closed"]
_URGENCIES = ["low", "medium", "high", "urgent"]
_SUBJECTS = [
    "Cannot log in to dashboard",
    "Billing question about last invoice",
    "Feature request: bulk export",
    "Data export bug — empty CSV",
    "Integration with Slack failing",
    "Outage report — API timing out",
    "Account upgrade request",
    "Refund for duplicate charge",
    "Webhook deliveries stopped",
    "Missing data in monthly report",
    "Permissions not syncing for new user",
    "Password reset email not arriving",
    "Mobile app crash on startup",
    "Invoice PDF download is blank",
    "Need help with API rate limits",
]


def _generate_tickets(n: int = 60) -> list[dict]:
    rng = random.Random(43)
    out: list[dict] = []
    epoch = datetime(2025, 6, 1)
    for i in range(n):
        roll = rng.random()
        # ~25% high-priority open tickets biased to high-spend customers,
        # so the NL demo later has interesting things to surface.
        if roll < 0.25:
            email = rng.choice(_HIGH_SPEND)
            urgency = rng.choice(["high", "urgent"])
            ticket_status = "open"
        elif roll < 0.7:
            email = rng.choice(CRM_EMAILS)
            urgency = rng.choice(_URGENCIES)
            ticket_status = rng.choice(_TICKET_STATUSES)
        else:
            email = rng.choice(FRESH_EMAILS)
            urgency = rng.choice(_URGENCIES)
            ticket_status = rng.choice(_TICKET_STATUSES)
        created = epoch + timedelta(
            days=rng.randint(0, 180),
            seconds=rng.randint(0, 86_400),
        )
        out.append(
            {
                "ticket_ref": f"TKT-{20000 + i}",
                "email": email,
                "title": rng.choice(_SUBJECTS),
                "ticket_status": ticket_status,
                "urgency": urgency,
                "created": created.isoformat(),
            }
        )
    return out


TICKETS: list[dict] = _generate_tickets()


# --- Endpoints -----------------------------------------------------------


@router.get("/orders")
def get_orders() -> list[dict]:
    return ORDERS


@router.get("/tickets")
def get_tickets() -> list[dict]:
    return TICKETS
