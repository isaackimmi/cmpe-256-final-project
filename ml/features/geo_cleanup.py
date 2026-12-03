"""Mark geographically misplaced POIs as non-recommendable in a Gold copy.

A POI whose great-circle distance to its region's robust center (the median
lat/lon of that region's POIs) exceeds a threshold gets is_recommendable=False.
Rows, IDs, column order, and embedding order are unchanged. The same mask is
applied to pois_clean.parquet and to the given feat_poi_stats_fold*.parquet
files; their feature values are not recomputed.

Usage:
    .venv/bin/python -m ml.features.geo_cleanup --src data/v2/audit_snapshot/gold \
        --dst data/v2/gold_v2 --max-km 300
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path

import numpy as np
import pandas as pd


def haversine_km(lat1, lon1, lat2, lon2) -> np.ndarray:
    lat1, lon1, lat2, lon2 = (np.radians(np.asarray(x, dtype="float64")) for x in (lat1, lon1, lat2, lon2))
    a = np.sin((lat2 - lat1) / 2) ** 2 + np.cos(lat1) * np.cos(lat2) * np.sin((lon2 - lon1) / 2) ** 2
    return 2 * 6371.0088 * np.arcsin(np.sqrt(np.clip(a, 0, 1)))


def region_distances(catalog: pd.DataFrame) -> pd.Series:
    """Distance (km) from each POI to the median lat/lon of its region's POIs."""
    valid = catalog["region_id"].notna() & catalog["lat"].between(-90, 90) & catalog["lon"].between(-180, 180)
    centers = catalog.loc[valid].groupby("region_id")[["lat", "lon"]].median()
    joined = catalog[["region_id"]].join(centers, on="region_id")
    distance = haversine_km(catalog["lat"], catalog["lon"], joined["lat"], joined["lon"])
    return pd.Series(np.where(valid, distance, np.nan), index=catalog.index, name="dist_to_region_center_km")


def misplaced_mask(catalog: pd.DataFrame, max_km: float) -> pd.Series:
    return region_distances(catalog).gt(max_km) & catalog["is_recommendable"].eq(True)


def apply_cleanup(src: Path, dst: Path, max_km: float, stats_files: list[str]) -> dict:
    catalog = pd.read_parquet(src / "pois_clean.parquet")
    distance = region_distances(catalog)
    flagged = distance.gt(max_km) & catalog["is_recommendable"].eq(True)
    flagged_ids = set(catalog.loc[flagged, "poi_id"])
    cleaned = catalog.copy()
    cleaned.loc[flagged, "is_recommendable"] = False
    dst.mkdir(parents=True, exist_ok=True)
    for name in ["pois_clean.parquet", *stats_files]:
        target = dst / name
        if target.is_symlink() or target.exists():
            target.unlink()
    cleaned.to_parquet(dst / "pois_clean.parquet", index=False)
    for name in stats_files:
        stats = pd.read_parquet(src / name)
        hit = stats["poi_id"].isin(flagged_ids)
        stats.loc[hit, "is_recommendable"] = False
        stats.to_parquet(dst / name, index=False)
    per_region = (catalog.loc[flagged].assign(dist=distance[flagged])
                  .groupby("region_id").agg(flagged=("poi_id", "size"), median_km=("dist", "median"),
                                            city=("city_name", lambda s: s.mode().iat[0] if len(s.mode()) else ""))
                  .join(catalog.loc[catalog["is_recommendable"].eq(True)].groupby("region_id").size().rename("recommendable"))
                  .sort_values("flagged", ascending=False))
    report = {"max_km": max_km, "flagged_total": int(flagged.sum()),
              "recommendable_before": int(catalog["is_recommendable"].eq(True).sum()),
              "recommendable_after": int(cleaned["is_recommendable"].eq(True).sum()),
              "regions_hit": int(len(per_region)),
              "per_region": per_region.reset_index().to_dict(orient="records")}
    (dst / "geo_cleanup_report.json").write_text(json.dumps(report, indent=2, default=str) + "\n")
    return report


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--src", type=Path, required=True)
    parser.add_argument("--dst", type=Path, required=True)
    parser.add_argument("--max-km", type=float, default=300.0)
    parser.add_argument("--stats-files", nargs="*", default=["feat_poi_stats_fold0.parquet"])
    args = parser.parse_args()
    result = apply_cleanup(args.src, args.dst, args.max_km, args.stats_files)
    print(json.dumps({k: v for k, v in result.items() if k != "per_region"}, indent=2))
    print(pd.DataFrame(result["per_region"]).head(40).to_string(index=False))
