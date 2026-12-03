"""Rank a planner request using the candidates returned by Stage 1."""

from __future__ import annotations

import argparse
from collections.abc import Collection, Mapping
import json
from numbers import Real
from pathlib import Path
import pickle
import re

import numpy as np
import pandas as pd
import pyarrow.parquet as pq

from ml.config import DATA_GOLD_DIR, N_FOLDS
from ml.ranking.features import (
    OPTIONAL_FEATURES,
    POI_DEFAULTS,
    SEMANTIC_FEATURES,
    SEMANTIC_WEIGHTS,
    TASTE_DEFAULTS,
    add_relative_features,
    feature_paths,
)
from ml.ranking.inference import load_ranker, model_feature_fold, predict_scores, verify_artifact_sources


FALLBACK_VERSION = "stage2-fallback-v1"
CATALOG_COLUMNS = {"poi_id", "region_id", "venue_schema", "is_recommendable", "lat", "lon"}
CATALOG_OPTIONAL = {"name", "city_name", "is_noise", "google_num_reviews"}
CONTRIBUTION_REASONS = {
    "user_cat_visits": "Your past visits include this type of place.",
    "user_prior_travel_cat_visits": "You've visited this type of place on past trips.",
    "user_cat_share": "Your past visits include this type of place.",
    "opportunity_lift": "Your past visits include this type of place.",
    "sem_sim_mean": "This place is similar to places in your travel history.",
    "sem_sim_max": "This place is similar to a place in your travel history.",
    "sem_sim_top3": "This place is similar to places in your travel history.",
    "sem_stage1a_score": "This place is similar to places in your travel history.",
    "log_train_tourist_visits": "Past travelers visited this place.",
    "log_google_reviews": "Review activity contributed to this recommendation.",
}


def _texts(value: object, field: str) -> set[str]:
    if not isinstance(value, list):
        raise ValueError(f"{field} must be a list.")
    return {item for item in value if isinstance(item, str) and item.strip()}


def _number(values: pd.Series) -> pd.Series:
    numeric = pd.to_numeric(values, errors="coerce").astype("float64")
    return numeric.where(numeric.abs() <= np.finfo(np.float32).max)


def _validate_poi_table(table: pd.DataFrame, required: set[str], name: str) -> None:
    missing = required.difference(table.columns)
    if missing:
        raise ValueError(f"{name} is missing columns: {', '.join(sorted(missing))}.")
    if table["poi_id"].isna().any() or table["poi_id"].duplicated().any():
        raise ValueError(f"{name} must have unique, non-null poi_id values.")


def _read_columns(path: Path, columns: set[str]) -> pd.DataFrame:
    available = pq.read_schema(path).names
    return pd.read_parquet(path, columns=[column for column in available if column in columns])


def _bounds_mask(places: pd.DataFrame, bounds: object) -> pd.Series:
    valid_coordinates = places["lat"].between(-90, 90) & places["lon"].between(-180, 180)
    if bounds is None:
        return valid_coordinates
    if not isinstance(bounds, Mapping):
        raise ValueError("bounds must be an object.")
    fields = {"west": 180, "south": 90, "east": 180, "north": 90}
    for field, limit in fields.items():
        value = bounds.get(field)
        if isinstance(value, bool) or not isinstance(value, Real) or not -limit <= value <= limit:
            raise ValueError(f"bounds.{field} must be between {-limit} and {limit}.")
    west, south, east, north = (bounds[field] for field in fields)
    if south > north:
        raise ValueError("bounds.south must be at or below bounds.north.")
    lng = places["lon"]
    longitude = lng.between(west, east) if west <= east else (lng >= west) | (lng <= east)
    return valid_coordinates & longitude & places["lat"].between(south, north)


def _retrieval_rows(candidates: pd.DataFrame, destination: str) -> pd.DataFrame:
    if not isinstance(candidates, pd.DataFrame):
        raise ValueError("Candidates must be a table of Stage 1 rows.")
    columns = ["poi_id", "stage1_rank", "stage1_score", *OPTIONAL_FEATURES]
    if not len(candidates):
        return pd.DataFrame(columns=columns).set_index("poi_id")
    if "poi_id" not in candidates:
        raise ValueError("Candidates must include poi_id.")
    if "trip_id" in candidates and candidates["trip_id"].nunique() > 1:
        raise ValueError("Candidates must belong to one request. Filter the export by trip_id.")
    if "dest_region_id" in candidates:
        region = candidates["dest_region_id"]
        candidates = candidates[region.isna() | region.eq(destination)]
    candidates = candidates[candidates["poi_id"].map(lambda value: isinstance(value, str) and bool(value.strip()))]
    rows = candidates.reindex(columns=columns).copy()
    for col in columns[1:]:
        rows[col] = _number(rows[col])
    rank = rows["stage1_rank"]
    rows["stage1_rank"] = rank.where((rank >= 1) & (rank == np.floor(rank)))
    for col in SEMANTIC_FEATURES:
        rows[col] = rows[col].where(rows[col].abs() <= 1.001)
    inconsistent = rows["sem_sim_top3"] > rows["sem_sim_max"] + 0.00001
    rows.loc[inconsistent, ["sem_sim_top3", "sem_stage1a_score"]] = np.nan
    blend = sum(weight * rows[feature] for feature, weight in SEMANTIC_WEIGHTS.items())
    rows["sem_stage1a_score"] = blend.fillna(rows["sem_stage1a_score"])
    stable = rows.sort_values(columns[1:], ascending=[True, *[False] * (len(columns) - 2)])
    return stable.drop_duplicates("poi_id").set_index("poi_id")


def _local_explanations(artifact: dict, rows: pd.DataFrame) -> dict[str, str]:
    features = artifact["features"]
    values = rows[features]
    contributions = artifact["model"].predict(values, pred_contrib=True, validate_features=True)
    contributions = pd.DataFrame(contributions[:, :-1], index=values.index, columns=features)
    explained = [name for name in CONTRIBUTION_REASONS if name in contributions]
    if not explained:
        return {}
    positive = contributions[explained].where((values[explained] > 0) & (contributions[explained] > 1e-8))
    positive = positive.dropna(how="all")
    return positive.idxmax(axis=1).map(CONTRIBUTION_REASONS).to_dict()


def _place_record(poi_id: str, place: pd.Series) -> dict:
    name, locality, schema = (place.get(key) for key in ("name", "city_name", "venue_schema"))
    category = re.sub(r"(?<=[a-z])(?=[A-Z])", " ", schema.removeprefix("schema:")) if isinstance(schema, str) else None
    return {
        "id": poi_id, "name": name if isinstance(name, str) and name.strip() else poi_id,
        "tripworld_region_id": place["region_id"], "lat": float(place["lat"]), "lng": float(place["lon"]),
        "locality": locality if isinstance(locality, str) else None, "category": category,
    }


def _planner_response(places: pd.DataFrame, ranked: pd.DataFrame, version: str, explanations: dict[str, str]) -> dict:
    results = []
    for rank, (poi_id, place) in enumerate(places.loc[ranked.index].iterrows(), start=1):
        explanation = explanations.get(poi_id, "Selected from places in this destination.")
        if ranked.at[poi_id, "preferred"]:
            explanation = "Matches a category you selected."
        results.append({**_place_record(poi_id, place), "rank": rank, "explanation": explanation})
    return {"model_version": version, "results": results}


class RecommendationRanker:
    """Load stable features once and reuse them for independent planner requests."""

    def __init__(self, catalog: pd.DataFrame, poi_stats: pd.DataFrame | None = None, artifact: dict | None = None):
        _validate_poi_table(catalog, CATALOG_COLUMNS, "POI catalog")
        self._catalog = catalog.set_index("poi_id")
        # Pandas Arrow string indexes repeatedly convert the full catalog when
        # looked up with request-local Python IDs. Cache a native hash index once;
        # keep names, regions, and other columns compact and Arrow-backed.
        self._catalog.index = pd.Index(self._catalog.index.to_numpy(dtype=object), dtype=object, name="poi_id")
        for name in ("lat", "lon", "google_num_reviews"):
            if name in self._catalog:
                self._catalog[name] = _number(self._catalog[name])
        self._stats = poi_stats.set_index("poi_id") if poi_stats is not None else pd.DataFrame()
        if poi_stats is not None:
            self._stats.index = pd.Index(self._stats.index.to_numpy(dtype=object), dtype=object, name="poi_id")
        self._artifact = artifact
        self.model_status = "loaded" if artifact else "no model configured"
        eligible = self._catalog[self._catalog["is_recommendable"].eq(True)]
        supply = eligible.groupby(["region_id", "venue_schema"], observed=True).size()
        self._city_shares = supply.div(supply.groupby(level="region_id").transform("sum")).unstack(fill_value=0)

    @classmethod
    def from_gold(cls, gold_dir: Path = DATA_GOLD_DIR, model_path: Path | None = None, *, fallback_fold: int = 0):
        """The catalog is required. Missing or incompatible model assets enable fallback."""
        if type(fallback_fold) is not int or not 0 <= fallback_fold < N_FOLDS:
            raise ValueError(f"fallback_fold must be an integer between 0 and {N_FOLDS - 1}.")
        artifact, fold, status = None, fallback_fold, "no model configured"
        if model_path is not None:
            try:
                artifact = load_ranker(model_path)
                fold = model_feature_fold(artifact)
                status = "loaded"
            except (OSError, ValueError, EOFError, pickle.UnpicklingError, ImportError, AttributeError) as exc:
                artifact = None
                status = f"model unavailable: {exc}"
        paths = feature_paths(gold_dir, fold)
        catalog = _read_columns(paths["poi_catalog"], CATALOG_COLUMNS | CATALOG_OPTIONAL)
        stats = None
        try:
            stats = _read_columns(paths["poi_stats"], {"poi_id", *POI_DEFAULTS})
            _validate_poi_table(stats, {"poi_id"}, "POI statistics")
            if artifact:
                verify_artifact_sources(artifact, {key: paths[key] for key in ("poi_catalog", "poi_stats")})
        except (OSError, ValueError) as exc:
            if artifact:
                status = f"model features unavailable: {exc}"
            artifact, stats = None, None
        if artifact and set(artifact["features"]).intersection(POI_DEFAULTS).difference(stats.columns):
            artifact, status = None, "POI statistics are missing model features"
        ranker = cls(catalog, stats, artifact)
        ranker.model_status = status
        return ranker

    def _taste(self, history: pd.DataFrame, home_region: str | None) -> pd.DataFrame:
        taste = pd.DataFrame(columns=list(TASTE_DEFAULTS))
        if history.empty:
            return taste
        by_category = history.groupby("venue_schema", observed=True)
        taste["user_cat_visits"] = by_category.size()
        taste["user_cat_share"] = taste["user_cat_visits"] / len(history)
        shares = self._city_shares.reindex(index=history["region_id"].unique(), columns=taste.index)
        taste["avg_hist_supply_share"] = shares.fillna(0).mean()
        taste["opportunity_lift"] = taste["user_cat_share"] / (taste["avg_hist_supply_share"] + 0.005)
        taste["was_available_in_history"] = (taste["avg_hist_supply_share"] > 0).astype(float)
        taste["user_cat_diversity"] = len(taste)
        taste["user_prior_travel_cat_visits"] = (
            by_category["region_id"].agg(lambda regions: regions.ne(home_region).sum())
            if home_region else np.nan
        )
        # Person 1 emits taste rows only for categories available in at least one history city.
        return taste[taste["was_available_in_history"].eq(1)]

    def _eligible_rows(
        self, candidates: pd.DataFrame, destination: str, visited: Collection[str], bounds: object = None,
    ) -> tuple[pd.DataFrame, pd.DataFrame]:
        retrieval = _retrieval_rows(candidates, destination)
        places = self._catalog.reindex(retrieval.index)
        eligible = (
            places["region_id"].eq(destination) & places["is_recommendable"].eq(True)
            & ~places.index.isin(visited) & _bounds_mask(places, bounds)
        )
        places = places[eligible.fillna(False)]
        return places, retrieval.loc[places.index]

    def _history(self, visited: Collection[str], destination: str) -> pd.DataFrame:
        history = self._catalog.loc[self._catalog.index.intersection(visited)]
        history = history[history["region_id"].ne(destination)].dropna(subset=["region_id", "venue_schema"])
        history = history[history["region_id"].str.strip().ne("") & history["venue_schema"].str.strip().ne("")]
        if "is_noise" in history:
            history = history[~history["is_noise"].eq(True)]
        return history

    def _feature_rows(
        self, places: pd.DataFrame, retrieval: pd.DataFrame, history: pd.DataFrame,
        month: int | None, home_region: str | None,
    ) -> pd.DataFrame:
        rows = retrieval.copy()
        taste = self._taste(history, home_region).reindex(places["venue_schema"])
        taste.index = places.index
        stats = self._stats.reindex(places.index)
        rows["dest_month"] = month
        rows["n_history_cities"] = history["region_id"].nunique()
        rows["n_history_pois"] = len(history)
        for name, default in POI_DEFAULTS.items():
            rows[name] = _number(stats[name]).fillna(default) if name in stats else default
        for name, default in TASTE_DEFAULTS.items():
            rows[name] = _number(taste[name]).fillna(default)
        if home_region is None:
            rows.loc[rows["user_cat_visits"] > 0, "user_prior_travel_cat_visits"] = np.nan
        if history.empty:
            rows[list(OPTIONAL_FEATURES)] = np.nan
        if self._artifact and self._artifact["format_version"] == 0:
            rows[list(OPTIONAL_FEATURES)] = rows[list(OPTIONAL_FEATURES)].fillna(0)
        rows = rows.astype("float32")
        # One request is one trip: percentile ranks over the whole scored pool, as in training.
        return add_relative_features(rows, self._artifact["features"], group=None) if self._artifact else rows

    def rank_request(
        self, request: Mapping[str, object], candidates: pd.DataFrame, *, retrieval_mode: str = "popularity",
        strategy: str = "auto",
    ) -> dict:
        """Return the planner's result shape using canonical TripWorld IDs."""
        if not isinstance(request, Mapping):
            raise ValueError("Request must be an object.")
        destination = request.get("tripworld_region_id", request.get("destination_region_id"))
        if not isinstance(destination, str) or not destination.strip():
            raise ValueError("A destination region ID is required.")
        if retrieval_mode not in ("popularity", "hybrid"):
            raise ValueError("retrieval_mode must be popularity or hybrid.")
        if strategy not in ("auto", "stage1"):
            raise ValueError("strategy must be auto or stage1.")
        visited = _texts(request.get("visited_place_ids", []), "visited_place_ids")
        preferred = _texts(request.get("preferred_categories", []), "preferred_categories")
        month = request.get("dest_month")
        if month is not None and (type(month) is not int or not 1 <= month <= 12):
            raise ValueError("dest_month must be an integer from 1 to 12.")
        home_region = request.get("home_region_id")
        if home_region is not None and (not isinstance(home_region, str) or not home_region.strip()):
            raise ValueError("home_region_id must be a nonempty string.")

        places, retrieval = self._eligible_rows(candidates, destination, visited, request.get("bounds"))
        stage1_version = f"stage1-{retrieval_mode}-score"
        if places.empty:
            return {"model_version": stage1_version if strategy == "stage1" else FALLBACK_VERSION, "results": []}
        preferred_places = places["venue_schema"].isin(preferred)
        if strategy == "stage1":
            rows = retrieval.assign(preferred=preferred_places)
            best = rows.sort_values(["preferred", "stage1_score", "poi_id"], ascending=[False, False, True]).head(10)
            return _planner_response(places, best, stage1_version, {})

        history = self._history(visited, destination)
        rows = self._feature_rows(places, retrieval, history, month, home_region).assign(preferred=preferred_places)
        artifact = self._artifact

        mode = artifact.get("training", {}).get("retrieval_mode") if artifact else None
        if artifact and mode is None:
            mode = "hybrid" if set(OPTIONAL_FEATURES).intersection(artifact["features"]) else "popularity"
        if artifact and mode == retrieval_mode and not history.empty:
            rows["score"] = predict_scores(artifact["model"], rows, artifact["features"])
            best = rows.sort_values(["preferred", "score", "poi_id"], ascending=[False, False, True]).head(10)
            version = artifact["model_version"]
            explanations = _local_explanations(artifact, best)
        else:
            rows["reviews"] = places["google_num_reviews"] if "google_num_reviews" in places else 0.0
            order = ["preferred", "user_cat_share", "log_train_tourist_visits", "reviews"]
            # Stage 1 scores can be personalized in a hybrid export. Cold-start uses catalog priors.
            if not history.empty or retrieval_mode == "popularity":
                order += ["stage1_score"]
            best = rows.sort_values([*order, "poi_id"], ascending=[*[False] * len(order), True]).head(10)
            version = FALLBACK_VERSION
            explanations = {
                poi_id: "Your past visits include this type of place."
                for poi_id in best.index[best["user_cat_share"] > 0]
            }

        return _planner_response(places, best, version, explanations)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--request", type=Path, required=True, help="Planner request JSON with canonical IDs")
    parser.add_argument("--candidates", type=Path, required=True, help="One request's Stage 1 candidate Parquet")
    parser.add_argument("--trip-id", type=int, help="Select a single trip from a batch export")
    parser.add_argument("--model", type=Path, help="Trusted Stage 2 joblib artifact")
    parser.add_argument("--gold-dir", type=Path, default=DATA_GOLD_DIR)
    parser.add_argument("--retrieval-mode", choices=("popularity", "hybrid"), default="popularity")
    parser.add_argument("--strategy", choices=("auto", "stage1"), default="auto")
    args = parser.parse_args()
    try:
        request = json.loads(args.request.read_text(encoding="utf-8"))
        filters = [("trip_id", "==", args.trip_id)] if args.trip_id is not None else None
        candidates = pd.read_parquet(args.candidates, filters=filters)
        ranker = RecommendationRanker.from_gold(args.gold_dir, args.model)
        response = ranker.rank_request(request, candidates, retrieval_mode=args.retrieval_mode, strategy=args.strategy)
        print(json.dumps(response, allow_nan=False))
    except (OSError, ValueError) as exc:
        parser.exit(1, f"Stage 2 request ranking: {exc}\n")


if __name__ == "__main__":
    main()
