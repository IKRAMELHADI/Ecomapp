from datetime import date, datetime, timezone

from deltalake.exceptions import TableNotFoundError
from fastapi import APIRouter, Depends, HTTPException, Query

from app.schemas.dashboard import AlertList, Summary
from app.security.auth import require_role
from app.services import alerts, summary

router = APIRouter(prefix="/v1/dashboard", tags=["dashboard"])
READERS = ("admin", "catalog_manager", "analyst", "logistics")


@router.get("/summary", response_model=Summary)
def get_summary(day: date | None = Query(None, alias="date"), user=Depends(require_role(*READERS))):
    try:
        return summary.build(day or datetime.now(timezone.utc).date())
    except TableNotFoundError:
        raise HTTPException(503, detail="table des KPI indisponible")


@router.get("/alerts", response_model=AlertList)
def get_alerts(
    since: datetime | None = None,
    limit: int = Query(50, ge=1, le=500),
    user=Depends(require_role(*READERS)),
):
    try:
        return alerts.build(since, limit)
    except TableNotFoundError:
        raise HTTPException(503, detail="table des alertes indisponible")
