"""Canonical per-destination HEAD/TAIL split of recommendable POIs.

Per destination region, take recommendable POIs with visits v = expm1(log_train_tourist_visits)
from feat_poi_stats_fold{k}. Sort by v descending, ties by poi_id ascending. HEAD is the smallest
prefix whose cumulative v reaches >= 50% of the region's total v; TAIL is the rest (including every
zero-visit POI). scripts/eval_personalization.py implements the same rule for evaluation.
"""

from __future__ import annotations

from pathlib import Path

import numpy as np
import pandas as pd
import pyarrow.parquet as pq

HEAD_MASS = 0.5
STATS_COLUMNS = ["poi_id", "region_id", "is_recommendable", "log_train_tourist_visits"]


def tail_labels_from_stats(stats: pd.DataFrame, head_mass: float = HEAD_MASS) -> pd.DataFrame:
    """Return region_id, v, is_tail, region_total and region_n_pois for each recommendable POI, by poi_id."""
    pois = stats.loc[stats["is_recommendable"].fillna(False).astype(bool), STATS_COLUMNS[:2] + STATS_COLUMNS[3:]]
    pois = pois.assign(v=np.expm1(pois["log_train_tourist_visits"].fillna(0.0).astype(float)).clip(lower=0.0))
    pois = pois.sort_values(["region_id", "v", "poi_id"], ascending=[True, False, True], kind="mergesort")
    visits = pois.groupby("region_id", sort=False)["v"]
    pois["region_total"] = visits.transform("sum")
    pois["region_n_pois"] = visits.transform("size")
    before = visits.cumsum() - pois["v"]
    # A POI is HEAD iff the prefix ending just before it is still short of the head mass.
    pois["is_tail"] = ~(before < head_mass * pois["region_total"])
    return pois.set_index("poi_id")[["region_id", "v", "is_tail", "region_total", "region_n_pois"]]


def tail_labels(gold_dir: Path, fold: int = 0) -> pd.DataFrame:
    """Read feat_poi_stats_fold{fold}; region_id/is_recommendable come from pois_clean only if stats lack them."""
    path = Path(gold_dir) / f"feat_poi_stats_fold{fold}.parquet"
    present = set(pq.read_schema(path).names)
    stats = pd.read_parquet(path, columns=[c for c in STATS_COLUMNS if c in present])
    missing = [c for c in STATS_COLUMNS if c not in present]
    if missing:
        catalog = pd.read_parquet(Path(gold_dir) / "pois_clean.parquet", columns=["poi_id", *missing])
        stats = stats.merge(catalog, on="poi_id", how="left")
    return tail_labels_from_stats(stats[STATS_COLUMNS])


def tail_poi_ids(gold_dir: Path, fold: int = 0) -> pd.Series:
    """TAIL POI ids as a string Series (named poi_id)."""
    labels = tail_labels(gold_dir, fold)
    return pd.Series(labels.index[labels["is_tail"].to_numpy()], name="poi_id", dtype=str)
