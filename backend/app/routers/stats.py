from fastapi import APIRouter, Depends
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from ..db import get_db
from ..models import Customer, IngestionRun, Order, Ticket
from ..schemas import StatsOut

router = APIRouter(prefix="/stats", tags=["stats"])


@router.get("", response_model=StatsOut)
def get_stats(db: Session = Depends(get_db)):
    customers = db.execute(select(func.count(Customer.id))).scalar_one()
    orders = db.execute(select(func.count(Order.id))).scalar_one()
    tickets = db.execute(select(func.count(Ticket.id))).scalar_one()
    last_runs = (
        db.execute(
            select(IngestionRun).order_by(IngestionRun.id.desc()).limit(10)
        )
        .scalars()
        .all()
    )
    return StatsOut(
        customers=customers,
        orders=orders,
        tickets=tickets,
        last_ingestion_runs=last_runs,
    )
