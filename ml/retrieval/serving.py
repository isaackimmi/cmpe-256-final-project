"""Prepare immutable, destination-local popularity data for request-time retrieval."""

from collections.abc import Collection
from pathlib import Path

import duckdb
import numpy as np
import pandas as pd
import pyarrow as pa
import pyarrow.parquet as pq

from ml.config import DEFAULT_TOP_K
from ml.retrieval.baseline_popularity import CITY_POPULARITY_SQL
from ml.serving_assets import ArtifactError, FeatureSnapshot, verify_hash


CATALOG_TYPES = {
    "poi_id": "text", "region_id": "text", "venue_schema": "text",
    "is_recommendable": "boolean", "is_noise": "boolean",
    "lat": "number", "lon": "number", "google_rating": "number", "google_num_reviews": "number",
}
POPULARITY_VERSION = "stage1-popularity-score"
CANDIDATE_COLUMNS = ["poi_id", "dest_region_id", "stage1_score", "stage1_rank"]
HYBRID_STATS = {
    "log_train_tourist_visits", "city_pop_pct_rank", "tourist_ratio", "log_google_reviews",
    "bayesian_rating", "has_google_rating", "log_n_users", "dist_to_center_km",
    "dest_cat_supply_share", "dest_city_total_pois",
}


def _read_poi_table(path: Path, required: dict[str, str], optional: dict[str, str]) -> pd.DataFrame:
    predicates = {
        "text": lambda dtype: pa.types.is_string(dtype) or pa.types.is_large_string(dtype),
        "boolean": pa.types.is_boolean,
        "number": lambda dtype: pa.types.is_floating(dtype) or pa.types.is_integer(dtype),
    }
    try:
        schema = pq.read_schema(path)
        missing = required.keys() - set(schema.names)
        if missing:
            raise ArtifactError(f"{path} is missing required columns: {', '.join(sorted(missing))}.")
        selected = {**required, **{name: kind for name, kind in optional.items() if name in schema.names}}
        for name, kind in selected.items():
            if not predicates[kind](schema.field(name).type):
                raise ArtifactError(f"{path} column {name} must be {kind}, got {schema.field(name).type}.")
        # Preserve compact Arrow strings instead of materializing hundreds of
        # thousands of Python string objects during every worker's startup.
        table = pd.read_parquet(path, columns=list(selected), dtype_backend="pyarrow")
    except ArtifactError:
        raise
    except (OSError, ValueError) as error:
        raise ArtifactError(f"Cannot read POI data from {path}: {error}") from error
    ids = table["poi_id"]
    if table.empty or ids.isna().any() or ids.str.strip().eq("").any() or ids.duplicated().any():
        raise ArtifactError(f"{path} must contain unique, nonblank POI IDs.")
    return table


def load_poi_tables(
    catalog_path: Path, stats_path: Path, snapshot: FeatureSnapshot, *,
    ranker_stats: Collection[str] = (), hybrid: bool = False,
) -> tuple[pd.DataFrame, pd.DataFrame]:
    """Load the same catalog and fold statistics used to train the selected models."""
    verify_hash(catalog_path, snapshot.poi_catalog_sha256)
    verify_hash(stats_path, snapshot.poi_stats_sha256)
    catalog_types = {**CATALOG_TYPES, **({"n_checkins": "number"} if hybrid else {})}
    catalog = _read_poi_table(catalog_path, catalog_types, {"name": "text", "city_name": "text", "country_name": "text"})
    stat_names = set(ranker_stats) | {"train_tourist_visits", "log_n_checkins"}
    if hybrid:
        stat_names.update(HYBRID_STATS)
    stats_types = {"poi_id": "text"}
    stats_types.update({name: "boolean" if name == "has_google_rating" else "number" for name in sorted(stat_names)})
    stats = _read_poi_table(stats_path, stats_types, {})
    if not catalog.loc[eligible_pois(catalog), "poi_id"].isin(stats["poi_id"]).all():
        raise ArtifactError(f"{stats_path} does not cover the eligible POI IDs in {catalog_path}.")
    return catalog, stats


def eligible_pois(catalog: pd.DataFrame) -> pd.Series:
    return (catalog["is_recommendable"].eq(True) & ~catalog["is_noise"].eq(True)
            & catalog["region_id"].notna() & catalog["lat"].between(-90, 90) & catalog["lon"].between(-180, 180))


def rank_city_popularity(
    catalog: pd.DataFrame, poi_stats: pd.DataFrame, *, hybrid: bool = False,
) -> pd.DataFrame:
    """Use the batch popularity formula and either mode's original membership tie-break."""
    columns = ["poi_id", "region_id", "is_recommendable", "google_rating", "google_num_reviews"]
    if hybrid:
        columns.append("n_checkins")
    priors = catalog.loc[eligible_pois(catalog), columns].merge(
        poi_stats[["poi_id", "train_tourist_visits", "log_n_checkins"]], on="poi_id", how="left", validate="one_to_one",
    )
    priors["train_tourist_visits"] = priors["train_tourist_visits"].fillna(0)
    priors["google_num_reviews"] = priors["google_num_reviews"].fillna(0)
    if hybrid:
        # The audited hybrid exporter uses the original raw check-in tie-break.
        priors["checkins"] = priors["n_checkins"].fillna(0)
    else:
        # The fold statistics store ln(1 + training check-ins). Recover integer ties.
        priors["checkins"] = np.rint(np.expm1(priors["log_n_checkins"].fillna(0).astype("float64")))
    counts = priors[["train_tourist_visits", "google_num_reviews", "checkins"]].to_numpy(dtype="float64")
    if not np.isfinite(counts).all() or (counts < 0).any():
        raise ArtifactError("Popularity priors must have finite, nonnegative counts.")
    with duckdb.connect() as con:
        con.register("poi_priors", priors)
        ranked = con.sql(f"{CITY_POPULARITY_SQL} ORDER BY dest_region_id, stage1_rank").df()
    if not np.isfinite(ranked["stage1_score"]).all():
        raise ArtifactError("Popularity priors produced nonfinite scores.")
    return ranked


class PopularityRetriever:
    version = POPULARITY_VERSION

    def __init__(self, catalog: pd.DataFrame, poi_stats: pd.DataFrame):
        ranked = rank_city_popularity(catalog, poi_stats)
        self._cities = dict(tuple(ranked.groupby("dest_region_id", sort=False)))
        self.destinations = frozenset(self._cities)

    def retrieve(self, destination: str, visited: Collection[str]) -> pd.DataFrame:
        city = self._cities[destination]
        rows = city.loc[~city["poi_id"].isin(visited)].head(DEFAULT_TOP_K).copy()
        rows["stage1_rank"] = np.arange(1, len(rows) + 1)
        return rows[CANDIDATE_COLUMNS]
