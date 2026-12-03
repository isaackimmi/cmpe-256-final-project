"""Accuracy guardrail plus long-tail, personalization and taste metrics on a fixed trip sample.

The sample is the set of trip IDs in --sample-from (e.g. the PR #28 hybrid stage1.parquet).
Accuracy uses the unchanged official grader (ml.evaluate.evaluate_predictions) with a temporary,
explicitly scoped trips table, exactly like ml/retrieval/evaluate_hybrid_sample.py.

Tail definition (shared with model training; keep identical):
  per destination region, recommendable POIs with v = expm1(log_train_tourist_visits) from
  feat_poi_stats_fold0, sorted by v desc then poi_id asc; HEAD is the smallest prefix whose
  cumulative v reaches >= 50% of the region total; TAIL is everything else (incl. zero-visit POIs).

Split: user-level 50/50 by md5(str(user_id)); even last hex digit -> tune, odd -> report.

Usage:
  .venv/bin/python scripts/eval_personalization.py \
      --gold-dir data/v2/audit_snapshot/gold \
      --sample-from data/v2/audit_snapshot/hybrid-ranking-run/stage1.parquet \
      --run popularity=data/v2/audit_snapshot/gold/candidates_popularity_top100_fold0.parquet \
      --run hybrid=data/v2/audit_snapshot/hybrid-ranking-run/stage1.parquet \
      --run hybrid_lgbm=data/v2/audit_snapshot/hybrid-ranking-run/predictions.parquet \
      --split all --out data/v2/eval/before.json
"""

from __future__ import annotations

import argparse
import hashlib
import json
import sys
import types
from dataclasses import dataclass
from pathlib import Path
from tempfile import TemporaryDirectory

import duckdb
import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from ml import evaluate  # noqa: E402

THREADS = 4
# Keep the official grader's DuckDB at <= THREADS threads without modifying ml/evaluate.py.
evaluate.duckdb = types.SimpleNamespace(connect=lambda *a, **k: duckdb.connect(config={"threads": THREADS}))

METRIC_ORDER = [
    "n_trips", "ndcg_10", "recall_10", "recall_100",
    "tail_recall_10", "tail_recall_100", "n_trips_with_tail_target", "tail_share_10", "novelty_10",
    "personalization_10", "personalization_destinations", "personalization_pairs", "coverage_10",
    "taste_match_10", "category_hit_10", "junk_share_10",
]
TABLE_COLUMNS = [
    "ndcg_10", "recall_10", "recall_100", "tail_recall_10", "tail_recall_100", "tail_share_10",
    "novelty_10", "personalization_10", "coverage_10", "taste_match_10", "category_hit_10", "junk_share_10",
]
JUNK_MAX_GOOGLE_REVIEWS = 10  # junk = zero train visits AND fewer than this many Google reviews (null counts as 0)


def split_of_user(user_id) -> str:
    """Stable 50/50 user split; independent of Python's hash seed and DuckDB version."""
    return "tune" if int(hashlib.md5(str(int(user_id)).encode()).hexdigest()[-1], 16) % 2 == 0 else "report"


def tail_labels(gold_dir: Path, fold: int = 0) -> pd.DataFrame:
    """Per recommendable POI: region_id, v, is_tail, region_total, region_n_pois. Indexed by poi_id."""
    stats = pd.read_parquet(Path(gold_dir) / f"feat_poi_stats_fold{fold}.parquet",
                            columns=["poi_id", "region_id", "is_recommendable", "log_train_tourist_visits"])
    pois = stats[stats["is_recommendable"].fillna(False).astype(bool)].copy()
    pois["v"] = np.expm1(pois["log_train_tourist_visits"].fillna(0.0).astype(float)).clip(lower=0.0)
    pois = pois.sort_values(["region_id", "v", "poi_id"], ascending=[True, False, True], kind="mergesort")
    grp = pois.groupby("region_id", sort=False)["v"]
    pois["region_total"] = grp.transform("sum")
    pois["region_n_pois"] = grp.transform("size")
    prior = grp.cumsum() - pois["v"]  # cumulative v before this POI
    # In HEAD iff the prefix ending just before it has not yet reached 50% of the total.
    pois["is_tail"] = ~(prior < 0.5 * pois["region_total"])
    return pois.set_index("poi_id")[["region_id", "v", "is_tail", "region_total", "region_n_pois"]]


@dataclass
class Context:
    gold_dir: Path
    fold: int
    split: str
    trips: pd.DataFrame            # trip_id, user_id, dest_region_id, n_target_pois
    targets: pd.DataFrame          # trip_id, poi_id (distinct)
    labels: pd.DataFrame           # tail labels indexed by poi_id
    history_share: pd.DataFrame    # trip_id, venue_schema, share
    poi_schema: pd.Series          # poi_id -> venue_schema
    pairs: list                    # (trip_a, trip_b) same-destination pairs
    n_pair_destinations: int
    n_recommendable_dest: int
    poi_reviews: pd.Series | None = None


def _pairs(trips: pd.DataFrame, max_pairs: int = 200, seed: int = 0) -> tuple[list, int]:
    rng = np.random.default_rng(seed)
    out, n_dest = [], 0
    for _, group in trips.sort_values("trip_id").groupby("dest_region_id", sort=True):
        ids = group["trip_id"].to_numpy()
        n = len(ids)
        if n < 2:
            continue
        n_dest += 1
        total = n * (n - 1) // 2
        if total <= max_pairs:
            out += [(ids[i], ids[j]) for i in range(n) for j in range(i + 1, n)]
            continue
        chosen = set()
        while len(chosen) < max_pairs:
            i, j = rng.choice(n, size=2, replace=False)
            chosen.add((min(i, j), max(i, j)))
        out += [(ids[i], ids[j]) for i, j in sorted(chosen)]
    return out, n_dest


def load_context(gold_dir: Path, sample_from: Path, split: str = "all", fold: int = 0) -> Context:
    gold_dir = Path(gold_dir)
    sample_ids = pd.read_parquet(sample_from, columns=["trip_id"])["trip_id"].drop_duplicates()
    trips = pd.read_parquet(gold_dir / "trips_multicity.parquet",
                            columns=["trip_id", "user_id", "fold", "dest_region_id", "n_target_pois"])
    trips = trips[trips["trip_id"].isin(sample_ids) & trips["fold"].eq(fold)].drop(columns="fold")
    if len(trips) != len(sample_ids):
        print(f"WARNING: {len(sample_ids) - len(trips)} sample trips are not fold-{fold} gold trips", file=sys.stderr)
    if split != "all":
        trips = trips[trips["user_id"].map(split_of_user).eq(split)]
    trips = trips.sort_values("trip_id").reset_index(drop=True)
    con = duckdb.connect(config={"threads": THREADS})
    con.register("ids", trips[["trip_id"]])
    targets = con.execute(
        f"SELECT DISTINCT t.trip_id, t.poi_id FROM read_parquet('{gold_dir / 'trip_targets_exploded.parquet'}') t "
        "JOIN ids USING (trip_id)").df()
    history = con.execute(
        f"SELECT h.trip_id, COALESCE(p.venue_schema, h.venue_schema) AS venue_schema "
        f"FROM read_parquet('{gold_dir / 'trip_history_exploded.parquet'}') h JOIN ids USING (trip_id) "
        f"LEFT JOIN read_parquet('{gold_dir / 'pois_clean.parquet'}') p ON p.poi_id = h.poi_id").df()
    con.close()
    history = history.dropna(subset=["venue_schema"])
    hist = history.groupby(["trip_id", "venue_schema"]).size().rename("n").reset_index()
    hist["share"] = hist["n"] / hist.groupby("trip_id")["n"].transform("sum")
    pois = pd.read_parquet(gold_dir / "pois_clean.parquet",
                           columns=["poi_id", "venue_schema", "region_id", "is_recommendable", "google_num_reviews"])
    labels = tail_labels(gold_dir, fold)
    dests = set(trips["dest_region_id"])
    n_rec = int((pois["is_recommendable"].fillna(False).astype(bool) & pois["region_id"].isin(dests)).sum())
    pairs, n_dest = _pairs(trips)
    return Context(gold_dir, fold, split, trips, targets, labels, hist[["trip_id", "venue_schema", "share"]],
                   pois.set_index("poi_id")["venue_schema"], pairs, n_dest, n_rec,
                   pois.set_index("poi_id")["google_num_reviews"].astype(float))


def read_run(path: Path, fold: int = 0) -> pd.DataFrame:
    """Read (trip_id, poi_id, score); falls back to stage1_score when there is no score column."""
    df = pd.read_parquet(path)
    if "fold" in df.columns:
        df = df[df["fold"].eq(fold)]
    col = "score" if "score" in df.columns else "stage1_score"
    return df[["trip_id", "poi_id", col]].rename(columns={col: "score"})


def rank_predictions(preds: pd.DataFrame, trip_ids, max_k: int = 100) -> pd.DataFrame:
    """Same ordering as ml.evaluate: max score per (trip, poi), score desc, poi_id asc."""
    p = preds[preds["trip_id"].isin(trip_ids)]
    p = p.groupby(["trip_id", "poi_id"], as_index=False)["score"].max()
    p = p.sort_values(["trip_id", "score", "poi_id"], ascending=[True, False, True], kind="mergesort")
    p["rank"] = p.groupby("trip_id").cumcount() + 1
    return p[p["rank"] <= max_k].reset_index(drop=True)


def accuracy(ctx: Context, preds: pd.DataFrame) -> dict:
    previous = evaluate.DATA_GOLD_DIR
    try:
        with TemporaryDirectory(prefix="eval-personalization-") as tmp:
            root = Path(tmp)
            gold = pd.read_parquet(ctx.gold_dir / "trips_multicity.parquet")
            gold[gold["trip_id"].isin(ctx.trips["trip_id"])].to_parquet(root / "trips_multicity.parquet", index=False)
            for name in ("trip_targets_exploded.parquet", "pois_clean.parquet"):
                (root / name).symlink_to((ctx.gold_dir / name).resolve())
            preds[["trip_id", "poi_id", "score"]].to_parquet(root / "preds.parquet", index=False)
            evaluate.DATA_GOLD_DIR = root
            return evaluate.evaluate_predictions(root / "preds.parquet", ctx.fold)
    finally:
        evaluate.DATA_GOLD_DIR = previous


def beyond_accuracy(ctx: Context, preds: pd.DataFrame) -> dict:
    ranked = rank_predictions(preds, ctx.trips["trip_id"])
    lab = ctx.labels
    ranked = ranked.join(lab[["is_tail", "v", "region_total", "region_n_pois"]], on="poi_id")
    top10 = ranked[ranked["rank"] <= 10]
    trips = ctx.trips[["trip_id"]]

    # Tail recall over trips with >= 1 tail target.
    tgt = ctx.targets.join(lab["is_tail"], on="poi_id")
    tail_tgt = tgt[tgt["is_tail"].eq(True)][["trip_id", "poi_id"]]
    n_tail = tail_tgt.groupby("trip_id").size().rename("n_tail")
    out = {}
    for k in (10, 100):
        hits = ranked[ranked["rank"] <= k].merge(tail_tgt, on=["trip_id", "poi_id"]).groupby("trip_id").size()
        rec = (hits.reindex(n_tail.index).fillna(0) / n_tail)
        out[f"tail_recall_{k}"] = round(float(rec.mean()), 5) if len(rec) else None
    out["n_trips_with_tail_target"] = int(len(n_tail))
    out["target_tail_share"] = round(float(tgt["is_tail"].eq(True).mean()), 5)

    # Per-trip top-10 aggregates; trips with no predictions count as 0 / empty.
    per_trip = top10.groupby("trip_id").agg(n=("poi_id", "size"), n_tail=("is_tail", lambda s: int(s.eq(True).sum())))
    per_trip = trips.set_index("trip_id").join(per_trip).fillna(0)
    share = (per_trip["n_tail"] / per_trip["n"].where(per_trip["n"] > 0)).fillna(0)
    out["tail_share_10"] = round(float(share.mean()), 5)
    nov = -np.log2((top10["v"] + 1.0) / (top10["region_total"] + top10["region_n_pois"]))
    out["novelty_10"] = round(float(nov.groupby(top10["trip_id"]).mean().mean()), 5)
    out["unlabeled_rate_10"] = round(float(top10["is_tail"].isna().mean()), 5)
    # Junk: no train visits AND < 10 Google reviews (unknown review count counts as 0). Per-trip share, then mean.
    if ctx.poi_reviews is not None:
        reviews = top10["poi_id"].map(ctx.poi_reviews).fillna(0.0)
        junk = (top10["v"].fillna(0.0).eq(0) & reviews.lt(JUNK_MAX_GOOGLE_REVIEWS)).astype(float)
        per_trip_junk = trips.set_index("trip_id").join(junk.groupby(top10["trip_id"]).sum().rename("junk")).fillna(0)
        out["junk_share_10"] = round(float((per_trip_junk["junk"] / per_trip["n"].where(per_trip["n"] > 0)).fillna(0).mean()), 5)

    # Personalization: 1 - mean Jaccard between same-destination trip pairs.
    sets = top10.groupby("trip_id")["poi_id"].agg(frozenset).to_dict()
    jac = []
    for a, b in ctx.pairs:
        sa, sb = sets.get(a, frozenset()), sets.get(b, frozenset())
        union = len(sa | sb)
        jac.append(len(sa & sb) / union if union else 1.0)
    out["personalization_10"] = round(1.0 - float(np.mean(jac)), 5) if jac else None
    out["personalization_destinations"] = ctx.n_pair_destinations
    out["personalization_pairs"] = len(ctx.pairs)

    out["coverage_10"] = round(top10["poi_id"].nunique() / ctx.n_recommendable_dest, 5) if ctx.n_recommendable_dest else None

    # Taste match: user's history share of each recommended item's category.
    cats = top10[["trip_id", "poi_id"]].assign(venue_schema=top10["poi_id"].map(ctx.poi_schema))
    cats = cats.merge(ctx.history_share, on=["trip_id", "venue_schema"], how="left")
    cats["share"] = cats["share"].fillna(0.0)
    cats["hit"] = (cats["share"] > 0).astype(float)
    agg = trips.set_index("trip_id").join(cats.groupby("trip_id")[["share", "hit"]].mean()).fillna(0)
    out["taste_match_10"] = round(float(agg["share"].mean()), 5)
    out["category_hit_10"] = round(float(agg["hit"].mean()), 5)
    return out


def evaluate_run(ctx: Context, preds: pd.DataFrame, with_accuracy: bool = True) -> dict:
    preds = preds[preds["trip_id"].isin(ctx.trips["trip_id"])]
    result = {"n_trips": int(len(ctx.trips))}
    if with_accuracy:
        acc = accuracy(ctx, preds)
        if acc["n_trips"] != len(ctx.trips):
            raise ValueError(f"Grader saw {acc['n_trips']} trips, expected {len(ctx.trips)}")
        result.update({k: acc[k] for k in ("ndcg_10", "recall_10", "recall_20", "recall_100", "hitrate_10", "mrr_10",
                                           "diversity_10")})
        result["grader_coverage_10"] = acc["coverage_10"]
    result.update(beyond_accuracy(ctx, preds))
    return result


def markdown_table(results: dict[str, dict], columns=TABLE_COLUMNS) -> str:
    cols = [c for c in columns if any(c in r for r in results.values())]
    lines = ["| run | " + " | ".join(cols) + " |", "|---|" + "---|" * len(cols)]
    for name, r in results.items():
        cells = []
        for c in cols:
            v = r.get(c)
            cells.append("" if v is None else (f"{v:.4f}" if isinstance(v, float) else str(v)))
        lines.append(f"| {name} | " + " | ".join(cells) + " |")
    return "\n".join(lines)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--gold-dir", type=Path, required=True)
    parser.add_argument("--sample-from", type=Path, required=True, help="Parquet whose trip_ids define the sample")
    parser.add_argument("--run", action="append", required=True, metavar="NAME=path.parquet",
                        help="Predictions (trip_id, poi_id, score|stage1_score); repeatable")
    parser.add_argument("--split", choices=["all", "tune", "report"], default="all")
    parser.add_argument("--fold", type=int, default=0)
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()

    ctx = load_context(args.gold_dir, args.sample_from, args.split, args.fold)
    results = {}
    for spec in args.run:
        name, _, path = spec.partition("=")
        if not name or not path:
            parser.error(f"--run must be NAME=path, got {spec!r}")
        results[name] = {"path": path, **evaluate_run(ctx, read_run(Path(path), args.fold))}
    payload = {
        "split": args.split, "fold": args.fold, "sample_from": str(args.sample_from), "gold_dir": str(args.gold_dir),
        "n_trips": int(len(ctx.trips)), "n_destinations": int(ctx.trips["dest_region_id"].nunique()),
        "tail_definition": "per-region recommendable POIs, v=expm1(log_train_tourist_visits); head=smallest prefix "
                           "(v desc, poi_id asc) reaching >=50% of region v; tail=rest",
        "split_rule": "md5(str(user_id)) last hex digit even -> tune, odd -> report",
        "runs": results,
    }
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(json.dumps(payload, indent=2) + "\n")
    print(f"split={args.split} trips={len(ctx.trips)} destinations={payload['n_destinations']} "
          f"personalization pairs={len(ctx.pairs)} over {ctx.n_pair_destinations} destinations")
    print(markdown_table(results))
    print(f"\nWrote {args.out}")


if __name__ == "__main__":
    main()
