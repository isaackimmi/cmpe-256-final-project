from fastapi import APIRouter
from ..services.recommendations import RecommendationServiceDep

router = APIRouter()


@router.get("/health")
def health() -> dict[str, str]:
    return {"status": "ok"}


@router.get("/ready")
def ready(service: RecommendationServiceDep) -> dict:
    """Report validated model availability separately from HTTP liveness."""
    return service.readiness()
