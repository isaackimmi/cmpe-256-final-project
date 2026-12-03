"""Home lookup includes model POI regions that are not travel destinations."""
from typing import Annotated

from fastapi import APIRouter, Query

from ..destination_catalog import Catalog, normalize
from ..models import Destination
from ..schemas.search import SearchPage, SearchParams
from ..services.recommendations import RecommendationServiceDep

router = APIRouter()


@router.get("/home-regions/search")
def search_home_regions(params: Annotated[SearchParams, Query()], service: RecommendationServiceDep) -> SearchPage[Destination]:
    # Keep the destination catalog's aliases/ranking. Append only additional
    # model regions, with stable pagination and no changes to destination IDs.
    items, cursor = [], 0
    with Catalog() as catalog:
        canonical = catalog.region_ids()
        while True:
            page = catalog.search_page(params.q, limit=100, offset=cursor)
            items.extend(Destination(
                id=row["region_id"], name=row["matched_alias"] or row["city_name"],
                country=row["country_name"], canonical_name=row["city_name"],
                canonical_metro_label=row["canonical_metro_label"], matched_alias=row["matched_alias"],
            ) for row in page["items"])
            if page["next_offset"] is None:
                break
            cursor = page["next_offset"]
    terms = normalize(params.q).split()
    if service.adapter is not None and (terms or not params.q.strip()):
        extras = []
        for region in service.adapter.home_regions:
            if region["id"] in canonical:
                continue
            text = normalize(" ".join(str(region.get(key) or "") for key in ("id", "name", "country")))
            if all(term in text for term in terms):
                extras.append(Destination(**region))
        items.extend(sorted(extras, key=lambda region: (normalize(region.name), region.id)))
    end = params.offset + params.limit
    return SearchPage(items=items[params.offset:end], next_offset=end if end < len(items) else None)
