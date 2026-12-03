"""Train the Stage 2 LightGBM LambdaRank reranker on all-fold Stage 1 candidates."""

from __future__ import annotations

import argparse
from contextlib import ExitStack, contextmanager
import json
import platform
import re
import time
from pathlib import Path
from tempfile import TemporaryDirectory

import duckdb
import joblib
import lightgbm as lgb
import pandas as pd
import pyarrow as pa
import pyarrow.parquet as pq

from ml.config import ARTIFACTS_DIR, DATA_GOLD_DIR, N_FOLDS, PREDS_DIR, RANDOM_SEED
from ml.ranking.features import (
    CANDIDATE_SCHEMA_VERSION,
    CONTEXT_FEATURES,
    FEATURE_COLS,
    OPTIONAL_FEATURES,
    PREPROCESSING,
    RELATIVE_DEFINITION,
    RELATIVE_FEATURES,
    RELATIVE_SOURCES,
    add_relative_features,
    assemble_matrix,
    audit_candidates,
    feature_paths,
    matrix_query,
    open_parquets,
    require_columns,
    require_unique_keys,
    retrieval_expressions,
    sha256_file,
    validate_feature_sources,
)
from ml.ranking.inference import MODEL_FORMAT_VERSION, predict_scores
from ml.ranking.longtail import tail_poi_ids


PREDICTION_BATCH_ROWS = 100_000
PREDICTION_SCHEMA = pa.schema([("trip_id", pa.int64()), ("poi_id", pa.string()), ("score", pa.float64())])


def _validate_training_sources(
    con: duckdb.DuckDBPyConnection, schemas: dict[str, dict[str, str]], val_fold: int,
    allow_unrecommendable_targets: bool = False,
) -> None:
    require_columns(
        schemas["trips"], "trips", "trip_id", "user_id", "fold", "dest_region_id", "n_target_pois",
        *CONTEXT_FEATURES,
    )
    require_columns(schemas["cv_folds"], "cv_folds", "user_id", "fold")
    require_columns(schemas["targets"], "targets", "trip_id", "fold", "poi_id")
    require_columns(schemas["poi_stats"], "poi_stats", "train_tourist_visits")
    require_unique_keys(con, "trips", "trip_id")
    require_unique_keys(con, "cv_folds", "user_id")

    wrong_user_fold = con.execute(f"""
        SELECT t.trip_id FROM trips t
        LEFT JOIN cv_folds f ON t.user_id = f.user_id
        WHERE t.fold IS NULL OR t.fold NOT BETWEEN 0 AND {N_FOLDS - 1}
            OR t.fold IS DISTINCT FROM f.fold
        LIMIT 1
    """).fetchone()
    if wrong_user_fold:
        raise ValueError(f"Gold trip fold disagrees with cv_folds.parquet (trip_id={wrong_user_fold[0]}).")

    # Catalog cleanup (e.g. ml.features.geo_cleanup) can mark visited POIs as
    # non-recommendable. Opting in keeps those visits as unreachable targets
    # (misses for every method) while every other target check still applies.
    recommendable_check = "" if allow_unrecommendable_targets else "OR p.is_recommendable IS DISTINCT FROM TRUE"
    if allow_unrecommendable_targets:
        unreachable = con.execute("""
            SELECT COUNT(*), COUNT(DISTINCT y.trip_id) FROM targets y
            JOIN poi_catalog p ON y.poi_id = p.poi_id WHERE p.is_recommendable IS DISTINCT FROM TRUE
        """).fetchone()
        print(f"Allowing {unreachable[0]:,} non-recommendable target visits in {unreachable[1]:,} trips (unreachable).")
    bad_target_group = con.execute(f"""
        WITH target_groups AS (
            SELECT y.trip_id, COUNT(*) AS n_targets, COUNT(DISTINCT y.poi_id) AS n_pois,
                COUNT(*) FILTER (WHERE y.fold IS DISTINCT FROM t.fold
                    {recommendable_check}
                    OR p.region_id IS DISTINCT FROM t.dest_region_id) AS invalid_targets
            FROM targets y
            LEFT JOIN trips t ON y.trip_id = t.trip_id
            LEFT JOIN poi_catalog p ON y.poi_id = p.poi_id
            GROUP BY y.trip_id
        )
        SELECT COALESCE(t.trip_id, g.trip_id) FROM trips t
        FULL JOIN target_groups g ON t.trip_id = g.trip_id
        WHERE t.trip_id IS NULL OR t.n_target_pois IS NULL OR t.n_target_pois < 1
            OR g.n_targets IS DISTINCT FROM t.n_target_pois
            OR g.n_targets <> g.n_pois OR g.invalid_targets > 0
        LIMIT 1
    """).fetchone()
    if bad_target_group:
        raise ValueError(f"Gold targets have an invalid fold, POI, or count (trip_id={bad_target_group[0]}).")

    # Cross-check the fold-specific table as well; a mislabeled or stale file
    # must not leak validation visits.
    wrong_poi_stats = con.execute("""
        WITH expected AS (
            SELECT poi_id, COUNT(*) AS n_visits FROM targets WHERE fold <> ? GROUP BY poi_id
        )
        SELECT s.poi_id FROM poi_stats s
        LEFT JOIN expected e ON s.poi_id = e.poi_id
        WHERE s.train_tourist_visits IS DISTINCT FROM COALESCE(e.n_visits, 0)
           OR NOT COALESCE(isfinite(s.log_train_tourist_visits::DOUBLE), FALSE)
           OR ABS(s.log_train_tourist_visits - LN(1.0 + COALESCE(e.n_visits, 0))) > 0.00001
        LIMIT 1
    """, [val_fold]).fetchone()
    if wrong_poi_stats:
        raise ValueError(
            f"feat_poi_stats_fold{val_fold}.parquet does not match tourist counts outside held-out fold {val_fold}. "
            f"Rebuild it with python -m ml.features.build_locality_features --val-fold {val_fold}."
        )


def _print_input_audit(
    con: duckdb.DuckDBPyConnection, schema: dict[str, str], feature_cols: list[str]
) -> None:
    print("Candidate schema:", ", ".join(f"{name} {dtype}" for name, dtype in schema.items()))
    optional = [feature for feature in feature_cols if feature in OPTIONAL_FEATURES]
    missing_sql = "".join(
        f", COALESCE(SUM(missing_{feature}), 0)::BIGINT AS missing_{feature}" for feature in optional
    )
    summary = con.execute(f"""
        WITH gold_counts AS (SELECT fold, COUNT(*) AS gold_trips FROM trips GROUP BY fold)
        SELECT g.fold, g.gold_trips, COUNT(c.trip_id) AS candidate_trips,
            COALESCE(SUM(c.n_candidates), 0)::BIGINT AS rows,
            MIN(c.n_candidates) AS min_per_trip, MEDIAN(c.n_candidates) AS median_per_trip,
            MAX(c.n_candidates) AS max_per_trip,
            COUNT(*) FILTER (WHERE c.n_candidates >= 10) AS trips_with_10
            {missing_sql}
        FROM gold_counts g
        LEFT JOIN candidate_groups c ON g.fold = c.fold
        GROUP BY g.fold, g.gold_trips
        ORDER BY g.fold
    """).df()
    print(summary.to_string(index=False))


@contextmanager
def _prepare_ranking_data(
    candidates_path: Path, val_fold: int, train_sample_trips: int | None, gold_dir: Path,
    *, exclude_features: tuple[str, ...] = (), threads: int | None = None, memory_limit: str | None = None,
    relative_features: bool = False, allow_unrecommendable_targets: bool = False,
):
    if not 0 <= val_fold < N_FOLDS:
        raise ValueError(f"val_fold must be between 0 and {N_FOLDS - 1}.")
    if train_sample_trips is not None and train_sample_trips < 1:
        raise ValueError("train_sample_trips must be positive.")
    # The shared exporters stamp the held-out fold in the filename. The row
    # fold can match Gold even when the retrieval model held out the wrong fold.
    export = re.fullmatch(r"candidates_(hybrid|popularity)_top\d+_fold(\d+)", candidates_path.stem)
    if export and int(export[2]) != val_fold:
        raise ValueError(f"Candidate export held out fold {export[2]}, but --val-fold is {val_fold}.")

    paths = {
        "candidates": candidates_path,
        **feature_paths(gold_dir, val_fold),
        "trips": gold_dir / "trips_multicity.parquet",
        "cv_folds": gold_dir / "cv_folds.parquet",
        "targets": gold_dir / "trip_targets_exploded.parquet",
    }
    config = {"preserve_insertion_order": False}
    if threads is not None:
        if threads < 1:
            raise ValueError("threads must be positive.")
        config["threads"] = threads
    if memory_limit is not None:
        config["memory_limit"] = memory_limit
    with TemporaryDirectory(prefix="tripworld-ranking-sql-") as spill, duckdb.connect(
        config={**config, "temp_directory": spill}
    ) as con:
        schemas = open_parquets(con, paths)
        validate_feature_sources(con, schemas)
        _validate_training_sources(con, schemas, val_fold, allow_unrecommendable_targets)
        schema = schemas["candidates"]
        audit_candidates(con, schema, training=True)
        retrieval = retrieval_expressions(schema)
        available = FEATURE_COLS + [feature for feature in OPTIONAL_FEATURES if feature in retrieval]
        if relative_features:
            available += [name for name in RELATIVE_FEATURES if RELATIVE_SOURCES[name] in available]
        unknown = set(exclude_features) - set(FEATURE_COLS + list(OPTIONAL_FEATURES) + list(RELATIVE_FEATURES))
        if unknown:
            raise ValueError(f"Unknown excluded features: {', '.join(sorted(unknown))}.")
        feature_cols = [feature for feature in available if feature not in exclude_features]
        if not feature_cols:
            raise ValueError("At least one model feature must be selected.")
        _print_input_audit(con, schema, available)

        limit = "LIMIT ?" if train_sample_trips is not None else ""
        train_params = [val_fold, RANDOM_SEED]
        if train_sample_trips is not None:
            train_params.append(train_sample_trips)
        con.execute(f"""
            CREATE TEMP TABLE train_trips AS
            SELECT trip_id, fold FROM candidate_groups
            WHERE fold <> ?
            ORDER BY HASH(trip_id, ?), trip_id
            {limit}
        """, train_params)
        con.execute("""
            CREATE TEMP TABLE val_trips AS
            SELECT trip_id FROM candidate_groups WHERE fold = ?
        """, [val_fold])
        if not con.execute("SELECT 1 FROM train_trips LIMIT 1").fetchone():
            raise ValueError("No training candidates. Use an all-fold Stage 1 export to fit the ranker.")
        if not con.execute("SELECT 1 FROM val_trips LIMIT 1").fetchone():
            raise ValueError(f"No candidates for validation fold {val_fold}.")

        train_folds = [
            fold for (fold,) in con.execute("SELECT DISTINCT fold FROM train_trips ORDER BY fold").fetchall()
        ]
        gold_trips, with_candidates, with_hits, recall = con.execute("""
            WITH hits AS (
                SELECT c.trip_id, COUNT(*) AS n_hits
                FROM candidates c
                JOIN targets y USING (trip_id, poi_id, fold)
                WHERE c.fold = ?
                GROUP BY c.trip_id
            )
            SELECT COUNT(*), COUNT(v.trip_id), COUNT(h.trip_id),
                AVG(COALESCE(h.n_hits, 0)::DOUBLE / t.n_target_pois)
            FROM trips t
            LEFT JOIN val_trips v USING (trip_id)
            LEFT JOIN hits h USING (trip_id)
            WHERE t.fold = ?
        """, [val_fold, val_fold]).fetchone()
        evaluation = {
            "fold": val_fold, "gold_trips": gold_trips, "trips_with_candidates": with_candidates,
            "trips_with_retrieved_targets": with_hits, "candidate_recall": recall,
        }
        yield con, schema, feature_cols, {
            "train_folds": train_folds, "evaluation": evaluation, "paths": paths,
            "retrieval_mode": export[1] if export else "hybrid" if retrieval else "popularity",
        }


def _training_matrix(con: duckdb.DuckDBPyConnection, schema: dict[str, str], features: list[str]) -> pd.DataFrame:
    if "log_train_tourist_visits" in features:
        # A traveler's own target visits cannot contribute to their training features.
        con.execute("""
            CREATE TEMP TABLE train_user_targets AS
            SELECT t.user_id, y.poi_id, COUNT(*) AS n_visits
            FROM targets y JOIN trips t USING (trip_id)
            SEMI JOIN (
                SELECT DISTINCT t.user_id FROM trips t JOIN train_trips s USING (trip_id)
            ) u ON t.user_id = u.user_id
            GROUP BY t.user_id, y.poi_id
        """)
    return assemble_matrix(con, schema, features, selected_trips="train_trips", exclude_training_user=True)


def load_joined_matrix(
    candidates_path: Path,
    val_fold: int,
    train_sample_trips: int | None = 40_000,
    *,
    gold_dir: Path | None = None,
) -> tuple[pd.DataFrame, pd.DataFrame, list[str]]:
    """Preserve the joined-matrix interface used by the ranking notebook."""
    with _prepare_ranking_data(
        candidates_path, val_fold, train_sample_trips, gold_dir or DATA_GOLD_DIR
    ) as (con, schema, feature_cols, _):
        train_df = _training_matrix(con, schema, feature_cols)
        val_df = assemble_matrix(con, schema, feature_cols, selected_trips="val_trips")
    return train_df, val_df, feature_cols


def _apply_tail_label_gain(train_df: pd.DataFrame, gold_dir: Path, val_fold: int) -> tuple[pd.DataFrame, dict]:
    """Grade positives: TAIL POIs (ml.ranking.longtail) get label 2, HEAD POIs keep 1, negatives 0.

    With LightGBM's default label_gain (2^label - 1) a TAIL hit is worth 3x a HEAD hit.
    The split uses feat_poi_stats_fold{val_fold}, which already excludes held-out visits.
    """
    is_tail = train_df["poi_id"].isin(set(tail_poi_ids(gold_dir, val_fold)))
    positive = train_df["label"] > 0
    train_df = train_df.assign(label=(positive.astype("int8") * (1 + is_tail.astype("int8"))).astype("int8"))
    return train_df, {
        "scheme": "graded: negative 0, HEAD positive 1, TAIL positive 2 (default label_gain 2^l-1)",
        "tail_definition": "ml.ranking.longtail (per region, head = smallest v-desc prefix with >=50% of visits)",
        "positives": int(positive.sum()), "tail_positives": int((positive & is_tail).sum()),
    }


def _fit_ranker(train_df: pd.DataFrame, feature_cols: list[str], threads: int | None) -> tuple[lgb.LGBMRanker, dict]:
    # Groups are contiguous in trip order. LambdaRank needs a positive/negative pair.
    train_summary = (train_df["label"] > 0).groupby(train_df["trip_id"], sort=False).agg(["size", "sum"])
    rankable = train_summary["sum"].between(1, train_summary["size"] - 1)
    train_groups = train_summary.loc[rankable, "size"].to_numpy()
    if not len(train_groups):
        raise ValueError("No training trips contain both a relevant and an irrelevant candidate.")
    train_df = train_df[train_df["trip_id"].isin(train_summary.index[rankable])]
    excluded_trips = len(train_summary) - len(train_groups)
    print(
        f"Fitting LambdaRank on {len(train_groups):,} trips and {len(train_df):,} rows "
        f"(excluded {excluded_trips:,} trips without a positive/negative pair)."
    )
    print("Model features:", ", ".join(feature_cols))

    # Use a fixed tree budget so the official holdout is never used for early
    # stopping or choosing an iteration count.
    model = lgb.LGBMRanker(
        objective="lambdarank",
        metric="ndcg",
        lambdarank_truncation_level=13,
        n_estimators=300,
        learning_rate=0.05,
        num_leaves=63,
        subsample_for_bin=100_000,
        colsample_bytree=0.8,
        random_state=RANDOM_SEED,
        deterministic=True,
        force_col_wise=True,
        n_jobs=threads or -1,
        verbosity=-1,
    )
    model.fit(train_df[feature_cols], train_df["label"], group=train_groups, eval_at=(10,))
    return model, {
        "trips_fitted": len(train_groups), "trips_without_pairs": excluded_trips, "rows_fitted": len(train_df),
        "parameters": {**model.get_params(), "eval_at": [10]},
        "own_user_excluded_from_tourist_count": "log_train_tourist_visits" in feature_cols,
    }


def _write_predictions(
    con: duckdb.DuckDBPyConnection, schema: dict[str, str], features: list[str], model: lgb.LGBMRanker,
    destination: Path, baseline: Path | None,
) -> int:
    query = matrix_query(schema, features, selected_trips="val_trips", include_baseline=baseline is not None,
                         include_labels=False)
    if any(feature in RELATIVE_FEATURES for feature in features):
        # Percentile features need each trip's full pool, so score the (one-fold) matrix in one piece.
        matrix = add_relative_features(con.execute(query).df(), features)
        keys = [pa.array(matrix["trip_id"], pa.int64()), pa.array(matrix["poi_id"].astype(str), pa.string())]
        scores = pa.array(predict_scores(model, matrix, features))
        pq.write_table(pa.Table.from_arrays([*keys, scores], schema=PREDICTION_SCHEMA), destination)
        if baseline is not None:
            pq.write_table(pa.Table.from_arrays([*keys, pa.array(matrix["baseline_score"], pa.float64())],
                                                schema=PREDICTION_SCHEMA), baseline)
        return len(matrix)
    relation = con.sql(query)
    # DuckDB 1.x used fetch_record_batch; both APIs stream a PyArrow reader.
    reader = (relation.to_arrow_reader(PREDICTION_BATCH_ROWS) if hasattr(relation, "to_arrow_reader")
              else con.execute(query).fetch_record_batch(PREDICTION_BATCH_ROWS))
    n_predictions = 0
    with ExitStack() as stack:
        stack.enter_context(reader)
        ranker_writer = stack.enter_context(pq.ParquetWriter(destination, PREDICTION_SCHEMA))
        baseline_writer = stack.enter_context(pq.ParquetWriter(baseline, PREDICTION_SCHEMA)) if baseline else None
        for batch in reader:
            keys = [batch["trip_id"], batch["poi_id"].cast(pa.string())]
            frame = batch.select(features).to_pandas()
            scores = pa.array(predict_scores(model, frame, features))
            ranker_writer.write_table(pa.Table.from_arrays([*keys, scores], schema=PREDICTION_SCHEMA))
            if baseline_writer is not None:
                baseline_writer.write_table(pa.Table.from_arrays([*keys, batch["baseline_score"]], schema=PREDICTION_SCHEMA))
            n_predictions += len(batch)
    return n_predictions


@contextmanager
def _staged_outputs(stem: str, run_dir: Path | None):
    if run_dir is not None:
        run_dir.parent.mkdir(parents=True, exist_ok=True)
        with TemporaryDirectory(prefix=".ranking-", dir=run_dir.parent) as temporary:
            staged = Path(temporary) / "run"
            staged.mkdir()
            yield staged / "ranker.joblib", staged / "predictions.parquet", staged
            staged.rename(run_dir)
        return
    PREDS_DIR.mkdir(parents=True, exist_ok=True)
    ARTIFACTS_DIR.mkdir(parents=True, exist_ok=True)
    preds_out = PREDS_DIR / f"{stem}.parquet"
    model_out = ARTIFACTS_DIR / f"{stem}.joblib"
    with TemporaryDirectory(dir=ARTIFACTS_DIR) as model_tmp, TemporaryDirectory(dir=PREDS_DIR) as preds_tmp:
        model_staging = Path(model_tmp) / model_out.name
        preds_staging = Path(preds_tmp) / preds_out.name
        yield model_staging, preds_staging, None
        model_staging.replace(model_out)
        preds_staging.replace(preds_out)


def train_and_predict(
    candidates_path: Path,
    val_fold: int = 0,
    train_sample_trips: int | None = 40_000,
    name: str = "lgbm_locality_v1",
    *,
    gold_dir: Path | None = None,
    run_dir: Path | None = None,
    dataset_revision: str | None = None,
    exclude_features: tuple[str, ...] = (),
    threads: int | None = None,
    memory_limit: str | None = None,
    tail_label_gain: bool = False,
    relative_features: bool = False,
    allow_unrecommendable_targets: bool = False,
) -> Path:
    if not name or name in {".", ".."} or Path(name).name != name:
        raise ValueError("Experiment name must be a nonempty filename component.")
    if run_dir is not None and run_dir.exists():
        raise FileExistsError(f"Run directory already exists: {run_dir}")

    start = time.perf_counter()
    stem = f"{name}_fold{val_fold}"
    with _prepare_ranking_data(
        candidates_path, val_fold, train_sample_trips, gold_dir or DATA_GOLD_DIR,
        exclude_features=exclude_features, threads=threads, memory_limit=memory_limit,
        relative_features=relative_features, allow_unrecommendable_targets=allow_unrecommendable_targets,
    ) as (con, schema, feature_cols, audit):
        evaluation = audit["evaluation"]
        print(
            f"Fold {val_fold}: {evaluation['trips_with_candidates']:,}/{evaluation['gold_trips']:,} trips "
            f"have candidates, candidate recall = {evaluation['candidate_recall']:.5f}."
        )
        train_df = _training_matrix(con, schema, feature_cols)
        label_scheme = {"scheme": "binary: positive 1, negative 0"}
        if tail_label_gain:
            train_df, label_scheme = _apply_tail_label_gain(train_df, gold_dir or DATA_GOLD_DIR, val_fold)
            print(f"Tail label gain: {label_scheme['tail_positives']:,}/{label_scheme['positives']:,} "
                  "training positives are TAIL (label 2).")
        model, training = _fit_ranker(train_df, feature_cols, threads)
        del train_df
        training.update({
            "tail_label_gain": tail_label_gain, "label_scheme": label_scheme,
            "allow_unrecommendable_targets": allow_unrecommendable_targets,
            "relative_features": {name: RELATIVE_SOURCES[name] for name in feature_cols if name in RELATIVE_SOURCES},
            "relative_feature_definition": RELATIVE_DEFINITION if relative_features else None,
            "candidate_file": candidates_path.name, "retrieval_mode": audit["retrieval_mode"],
            "folds_sampled": audit["train_folds"], "train_sample_trips": train_sample_trips,
            "excluded_features": sorted(set(exclude_features)), "lightgbm_version": lgb.__version__,
        })
        with _staged_outputs(stem, run_dir) as (model_path, preds_path, staged):
            baseline = staged / "stage1.parquet" if staged is not None else None
            evaluation["prediction_rows"] = _write_predictions(con, schema, feature_cols, model, preds_path, baseline)
            metadata = {
                "features": feature_cols, "format_version": MODEL_FORMAT_VERSION,
                "candidate_schema_version": CANDIDATE_SCHEMA_VERSION, "model_version": name,
                "preprocessing": PREPROCESSING, "training": training, "evaluation": evaluation,
            }
            if staged is not None:
                metadata["dataset_revision"] = dataset_revision
                metadata["inputs"] = {
                    key: {"file": path.name, "sha256": sha256_file(path)} for key, path in audit["paths"].items()
                }
            joblib.dump({**metadata, "model": model}, model_path)
            if staged is not None:
                manifest = {
                    **metadata, "environment": {"python": platform.python_version(), "duckdb": duckdb.__version__,
                                                  "pandas": pd.__version__, "pyarrow": pa.__version__},
                    "outputs": {path.name: sha256_file(path) for path in (model_path, preds_path, baseline)},
                }
                (staged / "manifest.json").write_text(json.dumps(manifest, indent=2, sort_keys=True) + "\n", encoding="utf-8")

    importance = pd.Series(model.booster_.feature_importance(importance_type="gain"), index=feature_cols)
    print(f"Top features by gain ({time.perf_counter() - start:.1f}s):")
    print(importance.nlargest(10).to_string())
    model_out = run_dir / "ranker.joblib" if run_dir is not None else ARTIFACTS_DIR / f"{stem}.joblib"
    preds_out = run_dir / "predictions.parquet" if run_dir is not None else PREDS_DIR / f"{stem}.parquet"
    print(f"Saved model: {model_out}")
    print(f"Saved predictions: {preds_out}")
    return preds_out


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--candidates", type=Path, help="All-fold Stage 1 candidate Parquet")
    parser.add_argument("--gold-dir", type=Path, default=DATA_GOLD_DIR)
    parser.add_argument("--val-fold", type=int, default=0, choices=range(N_FOLDS))
    parser.add_argument("--train-sample-trips", type=int, default=40_000)
    parser.add_argument("--name", default="lgbm_locality_v1")
    parser.add_argument("--run-dir", type=Path, help="New directory for a model, predictions, baseline and manifest")
    parser.add_argument("--dataset-revision", help="Source dataset revision to record in a run bundle")
    parser.add_argument("--exclude-features", nargs="+", default=(), metavar="FEATURE", help="Training ablation")
    parser.add_argument("--tail-label-gain", action="store_true",
                        help="Label TAIL positives 2 and HEAD positives 1 (ml.ranking.longtail split)")
    parser.add_argument("--relative-features", action="store_true",
                        help="Add within-trip percentile ranks of sem_sim_top3, sem_sim_max, two_tower_score, user_cat_share")
    parser.add_argument("--allow-unrecommendable-targets", action="store_true",
                        help="Keep visits to POIs a catalog cleanup marked non-recommendable as unreachable targets")
    parser.add_argument("--threads", type=int, help="Limit DuckDB and LightGBM worker threads")
    parser.add_argument("--memory-limit", help="DuckDB memory limit, for example 2GB")
    parser.add_argument("--audit-only", action="store_true", help="Validate and summarize the handoff without fitting")
    args = parser.parse_args()
    candidates = args.candidates or args.gold_dir / f"candidates_popularity_top100_fold{args.val_fold}.parquet"
    try:
        options = {"exclude_features": args.exclude_features, "threads": args.threads, "memory_limit": args.memory_limit,
                   "relative_features": args.relative_features,
                   "allow_unrecommendable_targets": args.allow_unrecommendable_targets}
        if args.audit_only:
            with _prepare_ranking_data(candidates, args.val_fold, args.train_sample_trips, args.gold_dir, **options) as (_, _, _, audit):
                print(json.dumps(audit["evaluation"], indent=2))
        else:
            train_and_predict(candidates, args.val_fold, args.train_sample_trips, args.name, gold_dir=args.gold_dir,
                              run_dir=args.run_dir, dataset_revision=args.dataset_revision,
                              tail_label_gain=args.tail_label_gain, **options)
    except (OSError, ValueError, duckdb.Error) as exc:
        parser.exit(1, f"Stage 2 training: {exc}\n")


if __name__ == "__main__":
    main()
