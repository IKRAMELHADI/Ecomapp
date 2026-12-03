from fastapi import APIRouter, Response
from prometheus_client import CONTENT_TYPE_LATEST, generate_latest

from app.services import freshness

router = APIRouter()


# Sans JWT : collecté par Prometheus sur le réseau interne, la gateway ne doit pas l'exposer.
@router.get("/metrics", include_in_schema=False)
def metrics():
    freshness.update_kpi_age()
    return Response(generate_latest(), media_type=CONTENT_TYPE_LATEST)
