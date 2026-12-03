"""Synthetic traveler profiles through the real online recommender (port of the audit's scenarios.py).

24 cases = {culture, outdoors, nightlife, mixed} x destinations [Q60, Q1490, Q35765, Q1861, Q64, Q84].
Each history is 6 real visits (2 most-reviewed matching POIs in each of 3 other source cities).
Assertions kept from the audit: 10 results, no visited place among candidates, every candidate in the
destination. Reports per-case category counts and, per profile type, the mean number of matching-category
items in the top 10 and the profile lift = that mean minus the mean count of the same categories in the
other profiles' top 10 at the same destination ("mixed" matches the union of the three category sets).

OnlineRecommender reads no places DB; --places-db only sets TRIPWORLD_PLACES_DB for backend code that does.
The destination list comes from backend.destination_catalog.Catalog (TRIPWORLD_DESTINATIONS_DB or bundled).

Usage:
  .venv/bin/python scripts/eval_profiles.py \
      --run-dir data/v2/audit_snapshot/hybrid-ranking-run \
      --gold-dir data/v2/audit_snapshot/gold \
      --hybrid-manifest data/v2/audit_snapshot/hybrid-serving/hybrid.manifest.json \
      --places-db data/v2/audit_snapshot/backend/places.sqlite \
      --out data/v2/eval/profiles_before.json
"""

from __future__ import annotations

import os

# torch, lightgbm and Homebrew each ship a libomp; >1 OpenMP thread segfaults in __kmp_suspend_initialize_thread.
# Set before any import (see docs/LOCAL_HYBRID.md). Prefer also exporting them before Python starts.
for _var in ("OMP_NUM_THREADS", "OPENBLAS_NUM_THREADS", "MKL_NUM_THREADS"):
    os.environ.setdefault(_var, "1")

import argparse  # noqa: E402
import json  # noqa: E402
import math  # noqa: E402
import sys  # noqa: E402
import time  # noqa: E402
from collections import Counter  # noqa: E402
from pathlib import Path  # noqa: E402

import numpy as np  # noqa: E402
import pandas as pd  # noqa: E402

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(Path(__file__).resolve().parent))

DESTINATIONS = ["Q60", "Q1490", "Q35765", "Q1861", "Q64", "Q84"]
SOURCE_POOL = ["Q84", "Q64", "Q60", "Q1861"]
PROFILE_CATEGORIES = {
    "culture": ["schema:Museum", "schema:ArtGallery"],
    "outdoors": ["schema:Park", "schema:Beach", "schema:Garden"],
    "nightlife": ["schema:BarOrPub", "schema:NightClub"],
}
PROFILE_CATEGORIES_ALL = {**PROFILE_CATEGORIES,
                          "mixed": sorted({c for cats in PROFILE_CATEGORIES.values() for c in cats})}
# The audit hardcodes these two Q1861 nightlife visits.
Q1861_NIGHTLIFE = ["foursquare:4f3e1cd0e4b0869411a454be", "foursquare:51599416e4b0862f1a7473a6"]


def build_profiles(catalog: pd.DataFrame, destination: str) -> tuple[list[str], dict[str, list[str]]]:
    sources = [r for r in SOURCE_POOL if r != destination][:3]
    profiles = {}
    for profile, categories in PROFILE_CATEGORIES.items():
        ids = []
        for region in sources:
            if region == "Q1861" and profile == "nightlife":
                selected = Q1861_NIGHTLIFE
            else:
                rows = catalog[catalog.region_id.eq(region) & catalog.is_recommendable & catalog.venue_schema.isin(categories)]
                selected = rows.sort_values(["google_num_reviews", "name"], ascending=[False, True]).head(2).index.tolist()
            assert len(selected) == 2, (destination, profile, region)
            ids += selected
        profiles[profile] = ids
    profiles["mixed"] = [profiles["culture"][0], profiles["outdoors"][1], profiles["nightlife"][2],
                         profiles["culture"][3], profiles["outdoors"][4], profiles["nightlife"][5]]
    return sources, profiles


def summarize(cases: list[dict]) -> dict:
    by = {(c["destination"], c["profile"]): c["profile_category_counts"] for c in cases}
    summary = {}
    for p in PROFILE_CATEGORIES_ALL:
        own, others, others_pure = [], [], []
        for d in DESTINATIONS:
            if (d, p) not in by:
                continue
            own.append(by[(d, p)][p])
            qs = [q for q in PROFILE_CATEGORIES_ALL if q != p and (d, q) in by]
            others.append(np.mean([by[(d, q)][p] for q in qs]))
            pure = [q for q in qs if q != "mixed"]
            others_pure.append(np.mean([by[(d, q)][p] for q in pure]))
        summary[p] = {
            "categories": PROFILE_CATEGORIES_ALL[p],
            "mean_matching_top10": round(float(np.mean(own)), 4),
            "mean_same_categories_in_other_profiles": round(float(np.mean(others)), 4),
            "lift": round(float(np.mean(own) - np.mean(others)), 4),
            "lift_vs_pure_profiles_only": round(float(np.mean(own) - np.mean(others_pure)), 4),
            "per_destination_matching": {d: by[(d, p)][p] for d in DESTINATIONS if (d, p) in by},
        }
    return summary


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--run-dir", type=Path, required=True)
    parser.add_argument("--gold-dir", type=Path, required=True)
    parser.add_argument("--hybrid-manifest", type=Path, default=None,
                        help="Required when the ranker was trained on hybrid retrieval")
    parser.add_argument("--places-db", type=Path, default=None, help="Sets TRIPWORLD_PLACES_DB")
    parser.add_argument("--destinations-db", type=Path, default=None,
                        help="Destination catalog SQLite (default: TRIPWORLD_DESTINATIONS_DB or bundled artifact)")
    parser.add_argument("--dest-month", type=int, default=6)
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()
    if args.places_db is not None:
        os.environ["TRIPWORLD_PLACES_DB"] = str(args.places_db.resolve())

    from backend.destination_catalog import Catalog
    from ml.ranking.online import OnlineRecommender
    from eval_personalization import tail_labels

    catalog = pd.read_parquet(args.gold_dir / "pois_clean.parquet").set_index("poi_id")
    labels = tail_labels(args.gold_dir)
    with Catalog(args.destinations_db) as c:
        engine = OnlineRecommender.from_bundle(args.run_dir, args.gold_dir, c.region_ids(),
                                               hybrid_manifest=args.hybrid_manifest)
    readiness = engine.readiness()
    print("READINESS", readiness, flush=True)

    cases, failures = [], []
    for destination in DESTINATIONS:
        sources, profiles = build_profiles(catalog, destination)
        for profile, ids in profiles.items():
            request = {"tripworld_region_id": destination, "visited_place_ids": ids,
                       "dest_month": args.dest_month, "home_region_id": sources[0]}
            t = time.perf_counter()
            pool = engine.score(request)
            elapsed = time.perf_counter() - t
            results = pool.select()["results"]
            all_ids = [x.place["id"] for x in pool.candidates]
            top_ids = [r["id"] for r in results]
            schemas = [catalog.loc[i, "venue_schema"] for i in top_ids]
            counts = {p: sum(s in cats for s in schemas) for p, cats in PROFILE_CATEGORIES_ALL.items()}
            checks = {
                "ten_results": len(results) == 10,
                "unique_candidates": len(set(all_ids)) == len(all_ids),
                "no_visited": not set(ids) & set(all_ids),
                "destination_match": all(x.place["tripworld_region_id"] == destination for x in pool.candidates),
                "finite_scores": all(x.raw_model_score is None or math.isfinite(x.raw_model_score)
                                     for x in pool.candidates),
            }
            failed = [k for k, ok in checks.items() if not ok]
            if failed:
                failures.append({"destination": destination, "profile": profile, "failed": failed})
            n_tail = int(labels["is_tail"].reindex(top_ids).fillna(False).astype(bool).sum())
            cases.append({
                "destination": destination, "profile": profile, "request": request,
                "model_version": pool.model_version, "retrieval_version": pool.retrieval_version,
                "history": [{"id": pid, "name": catalog.loc[pid, "name"], "country": catalog.loc[pid, "country_name"],
                             "schema": catalog.loc[pid, "venue_schema"]} for pid in ids],
                "profile_category_counts": counts,
                "top10_category_counts": dict(Counter(schemas).most_common()),
                "top10_tail_count": n_tail,
                "top10": [{"rank": r["rank"], "id": r["id"], "name": r.get("name"), "schema": s,
                           "is_tail": bool(labels["is_tail"].get(r["id"], False))} for r, s in zip(results, schemas)],
                "checks": checks, "seconds": round(elapsed, 3), "candidate_count": len(pool.candidates),
            })
            print(f"CASE {destination:7s} {profile:9s} counts={counts} tail={n_tail} "
                  f"top3={[(r.get('name'), s) for r, s in zip(results[:3], schemas[:3])]}", flush=True)

    summary = summarize(cases)
    jac = []
    for d in DESTINATIONS:
        sets = [set(r["id"] for r in c["top10"]) for c in cases if c["destination"] == d]
        jac += [len(a & b) / len(a | b) for i, a in enumerate(sets) for b in sets[i + 1:] if a | b]
    payload = {
        "run_dir": str(args.run_dir), "gold_dir": str(args.gold_dir), "hybrid_manifest": str(args.hybrid_manifest),
        "readiness": readiness, "n_cases": len(cases), "failures": failures,
        "summary": summary,
        "cross_profile_mean_jaccard_top10": round(float(np.mean(jac)), 4) if jac else None,
        "mean_top10_tail_count": round(float(np.mean([c["top10_tail_count"] for c in cases])), 4),
        "cases": cases,
    }
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(json.dumps(payload, indent=2, default=str) + "\n")

    print("\n| profile | mean matching in top10 | same cats in other profiles | lift | lift vs pure only |")
    print("|---|---|---|---|---|")
    for p, s in summary.items():
        print(f"| {p} | {s['mean_matching_top10']:.2f} | {s['mean_same_categories_in_other_profiles']:.2f} | "
              f"{s['lift']:+.2f} | {s['lift_vs_pure_profiles_only']:+.2f} |")
    print(f"\ncross-profile mean Jaccard@10 (same destination): {payload['cross_profile_mean_jaccard_top10']}; "
          f"mean tail items in top10: {payload['mean_top10_tail_count']}")
    print(f"assertion failures: {len(failures)}")
    print(f"Wrote {args.out}")
    if failures:
        raise SystemExit(f"{len(failures)} cases failed assertions: {failures}")


if __name__ == "__main__":
    main()
