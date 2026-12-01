from typing import Annotated

from fastapi import APIRouter, HTTPException, Query

from ..place_catalog import CatalogUnavailable, search
from ..models import Place
from ..schemas.search import SearchPage, SearchParams

router = APIRouter()


@router.get("/places/search")
def search_places(params: Annotated[SearchParams, Query()]) -> SearchPage[Place]:
    try:
        return search(params)
    except CatalogUnavailable as error:
        raise HTTPException(status_code=503, detail=str(error)) from error
