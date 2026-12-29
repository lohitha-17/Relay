from datetime import datetime, timedelta, timezone

from fastapi import APIRouter, Depends, Query
from sqlalchemy import case, func, select
from sqlalchemy.orm import Session

from backend.app.database import get_db
from backend.app.models import Delivery

router = APIRouter(prefix="/api/v1/dashboard", tags=["dashboard"])

PENDING_STATUSES = ("queued", "processing", "retrying")


@router.get("/stats")
def get_dashboard_stats(session: Session = Depends(get_db)) -> dict[str, int | float]:
    totals = session.execute(
        select(
            func.count(Delivery.id),
            func.sum(case((Delivery.status == "succeeded", 1), else_=0)),
            func.sum(case((Delivery.status == "failed", 1), else_=0)),
            func.sum(case((Delivery.status.in_(PENDING_STATUSES), 1), else_=0)),
        )
    ).one()
    total, succeeded, failed, pending = (int(value or 0) for value in totals)
    return {
        "total_deliveries": total,
        "successful_deliveries": succeeded,
        "failed_deliveries": failed,
        "pending_deliveries": pending,
        "success_rate": round((succeeded / total * 100) if total else 0, 1),
    }


@router.get("/trend")
def get_delivery_trend(
    days: int = Query(default=14, ge=7, le=90),
    session: Session = Depends(get_db),
) -> list[dict[str, int | str]]:
    start_day = datetime.now(timezone.utc).date() - timedelta(days=days - 1)
    rows = session.execute(
        select(
            func.date(Delivery.created_at).label("delivery_day"),
            func.count(Delivery.id).label("total"),
            func.sum(case((Delivery.status == "succeeded", 1), else_=0)).label("succeeded"),
            func.sum(case((Delivery.status == "failed", 1), else_=0)).label("failed"),
        )
        .where(Delivery.created_at >= start_day)
        .group_by(func.date(Delivery.created_at))
    ).all()
    trend = {
        str(row.delivery_day): {
            "total": int(row.total or 0),
            "succeeded": int(row.succeeded or 0),
            "failed": int(row.failed or 0),
        }
        for row in rows
    }
    return [
        {
            "date": (start_day + timedelta(days=offset)).isoformat(),
            **trend.get(
                (start_day + timedelta(days=offset)).isoformat(),
                {"total": 0, "succeeded": 0, "failed": 0},
            ),
        }
        for offset in range(days)
    ]
