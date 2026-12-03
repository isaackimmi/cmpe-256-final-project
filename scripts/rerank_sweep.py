"""Popularity-penalty re-ranking sweep (the long-tail knob).

final = z_trip(score) - beta * z_trip(log1p(v)), with v = expm1(log_train_tourist_visits) from
feat_poi_stats_fold{fold} (so log1p(v) == log_train_tourist_visits) and z_trip the within-trip z-score.
POIs missing from the stats table get v = 0. A trip with constant values gets z = 0.

Every beta is scored with all eval_personalization metrics on the `tune` and `report` splits. The beta
selected on tune is the one with the largest tail_recall_10 among betas with ndcg_10 >= --ndcg-floor.

Usage:
  .venv/bin/python scripts/rerank_sweep.py \
      --preds data/v2/audit_snapshot/hybrid-ranking-run/predictions.parquet \
      --gold-dir data/v2/audit_snapshot/gold \
      --sample-from data/v2/audit_snapshot/hybrid-ranking-run/stage1.parquet \
      --name pr28_lgbm --ndcg-floor 0.25
Writes data/v2/eval/rerank_<name>.json and data/v2/eval/rerank_<name>.png.
"""

from __future__ import annotations

import os

# Same libomp guard as eval_profiles.py, in case a caller's preds pipeline pulls in torch + lightgbm.
for _var in ("OMP_NUM_THREADS", "OPENBLAS_NUM_THREADS", "MKL_NUM_THREADS"):
    os.environ.setdefault(_var, "1")

import argparse
import json
import sys
from pathlib import Path

import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parent))
import eval_personalization as ep  # noqa: E402

BETAS = [0.0, 0.1, 0.2, 0.3, 0.5, 0.75, 1.0, 1.5]
SWEEP_COLUMNS = ["ndcg_10", "recall_10", "recall_100", "tail_recall_10", "tail_recall_100", "tail_share_10",
                 "novelty_10", "personalization_10", "coverage_10", "taste_match_10", "category_hit_10"]


def _z(values: pd.Series, groups: pd.Series) -> pd.Series:
    g = values.groupby(groups)
    std = g.transform("std", ddof=0)
    return ((values - g.transform("mean")) / std.where(std > 0)).fillna(0.0)


def rerank(preds: pd.DataFrame, log_visits: pd.Series, beta: float) -> pd.DataFrame:
    """Return (trip_id, poi_id, score) with the popularity-penalised score."""
    p = preds.groupby(["trip_id", "poi_id"], as_index=False)["score"].max()
    lv = p["poi_id"].map(log_visits).fillna(0.0).astype(float)
    final = _z(p["score"].astype(float), p["trip_id"]) - beta * _z(lv, p["trip_id"])
    return p.assign(score=final)


def select_beta(rows: list[dict], floor: float) -> float | None:
    ok = [r for r in rows if r["ndcg_10"] is not None and r["ndcg_10"] >= floor]
    if not ok:
        return None
    best = max(ok, key=lambda r: (r["tail_recall_10"], -r["beta"]))
    return best["beta"]


def plot(tune: list[dict], report: list[dict], selected: float | None, floor: float, title: str, out: Path) -> None:
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    fig, axes = plt.subplots(1, 2, figsize=(11, 4.5))
    for ax, ykey, ylabel in ((axes[0], "tail_recall_10", "tail_recall@10"),
                             (axes[1], "personalization_10", "personalization@10")):
        for rows, color, label in ((tune, "#2b6cb0", "tune"), (report, "#c05621", "report")):
            xs = [r["ndcg_10"] for r in rows]
            ys = [r[ykey] for r in rows]
            ax.plot(xs, ys, "-o", color=color, label=label, ms=4, lw=1.2)
            for r in rows:
                ax.annotate(f"β={r['beta']:g}", (r["ndcg_10"], r[ykey]), fontsize=7, color=color,
                            xytext=(3, 3), textcoords="offset points")
            if selected is not None:
                s = next(r for r in rows if r["beta"] == selected)
                ax.plot([s["ndcg_10"]], [s[ykey]], "*", color=color, ms=13, mec="black", mew=0.6)
        ax.axvline(floor, color="grey", ls="--", lw=0.8, label=f"ndcg floor {floor:g}")
        ax.set_xlabel("NDCG@10 (guardrail)")
        ax.set_ylabel(ylabel)
        ax.grid(alpha=0.3)
        ax.legend(fontsize=8)
    fig.suptitle(f"{title}: popularity-penalty sweep (★ = selected on tune)")
    fig.tight_layout()
    fig.savefig(out, dpi=130)
    plt.close(fig)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--preds", type=Path, required=True, help="trip_id, poi_id, score (all candidates per trip)")
    parser.add_argument("--gold-dir", type=Path, required=True)
    parser.add_argument("--sample-from", type=Path, required=True, help="Parquet whose trip_ids define the sample")
    parser.add_argument("--name", default="run", help="Output basename suffix")
    parser.add_argument("--out-dir", type=Path, default=Path("data/v2/eval"))
    parser.add_argument("--ndcg-floor", type=float, default=0.25)
    parser.add_argument("--betas", type=float, nargs="+", default=BETAS)
    parser.add_argument("--fold", type=int, default=0)
    args = parser.parse_args()

    preds = ep.read_run(args.preds, args.fold)
    stats = pd.read_parquet(args.gold_dir / f"feat_poi_stats_fold{args.fold}.parquet",
                            columns=["poi_id", "log_train_tourist_visits"])
    log_visits = stats.set_index("poi_id")["log_train_tourist_visits"]
    per_trip = preds.groupby("trip_id").size()
    print(f"preds: {len(preds)} rows, {preds['trip_id'].nunique()} trips, "
          f"{per_trip.min()}-{per_trip.max()} candidates per trip")

    sweeps = {}
    for split in ("tune", "report"):
        ctx = ep.load_context(args.gold_dir, args.sample_from, split, args.fold)
        scoped = preds[preds["trip_id"].isin(ctx.trips["trip_id"])]
        rows = []
        for beta in args.betas:
            m = ep.evaluate_run(ctx, rerank(scoped, log_visits, beta))
            rows.append({"beta": beta, **m})
            print(f"  {split:6s} beta={beta:<5g} ndcg={m['ndcg_10']:.4f} tail_r10={m['tail_recall_10']:.4f} "
                  f"pers={m['personalization_10']:.4f}", flush=True)
        sweeps[split] = {"n_trips": int(len(ctx.trips)), "rows": rows}

    selected = select_beta(sweeps["tune"]["rows"], args.ndcg_floor)
    args.out_dir.mkdir(parents=True, exist_ok=True)
    out_json = args.out_dir / f"rerank_{args.name}.json"
    out_png = args.out_dir / f"rerank_{args.name}.png"
    out_json.write_text(json.dumps({
        "preds": str(args.preds), "formula": "z_trip(score) - beta * z_trip(log1p(v))",
        "selection_rule": f"max tail_recall_10 on tune s.t. ndcg_10 >= {args.ndcg_floor}",
        "ndcg_floor": args.ndcg_floor, "selected_beta": selected,
        "selected_report": next((r for r in sweeps["report"]["rows"] if r["beta"] == selected), None),
        "sweeps": sweeps,
    }, indent=2) + "\n")
    plot(sweeps["tune"]["rows"], sweeps["report"]["rows"], selected, args.ndcg_floor, args.name, out_png)

    for split in ("tune", "report"):
        table = {f"β={r['beta']:g}" + (" *" if r["beta"] == selected else ""): r for r in sweeps[split]["rows"]}
        print(f"\n### {split} split ({sweeps[split]['n_trips']} trips)")
        print(ep.markdown_table(table, SWEEP_COLUMNS))
    print(f"\nSelected beta on tune (ndcg_10 >= {args.ndcg_floor}): {selected}")
    print(f"Wrote {out_json} and {out_png}")


if __name__ == "__main__":
    main()
