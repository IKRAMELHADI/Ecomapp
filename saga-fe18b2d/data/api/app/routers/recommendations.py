from deltalake.exceptions import TableNotFoundError
from fastapi import APIRouter, Depends, HTTPException, Query

from app.schemas.recommendations import RecommendationList
from app.security.auth import optional_token
from app.services import recommendations

router = APIRouter(prefix="/v1", tags=["recommendations"])


@router.get("/recommendations", response_model=RecommendationList)
def get_recommendations(
    product_id: int | None = Query(None, ge=1, le=2147483647),
    limit: int = Query(4, ge=1, le=10),
    user=Depends(optional_token),
):
    try:
        return recommendations.build(product_id, limit)
    except (TableNotFoundError, LookupError):
        raise HTTPException(503, detail="recommandations indisponibles")
