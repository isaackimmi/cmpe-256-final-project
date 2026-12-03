# Local hybrid / Two-Tower recommender

This work builds on PR #25. It keeps the existing Two-Tower architecture and
checkpoint unchanged and supplies the month and home-region inputs it requires.
The new month control is the shadcn Select; home search reuses the existing
shadcn Command-based catalog picker. These are explicit user selections, not
guesses made by the backend. Editing either input resets feedback; opening and
closing an unchanged editor or browsing the map preserves it.

Home search uses `GET /home-regions/search`: destination names/aliases plus
additional regions in the matching model POIs. The audit found 723 recorded
home regions, including eight outside the 1,165 trip destinations. Those homes
remain selectable without adding unsupported destinations to the destination
picker. Hybrid candidate export is scoped to the app's 1,165 destination IDs;
all 1,165 recorded trip destinations are covered. Embeddings retain all POIs
for history, including POI-only regions outside that target set.

## Generate the semantic files

Prepare the same Gold snapshot used for model serving, including
`pois_clean.parquet`, `feat_poi_stats_fold0.parquet`, trips, target labels, CV
assignments, history, and locality/taste features. Do not mix independently
cleaned POI IDs or reorder embeddings without their ID table.

The existing [ML runbook](../ml/README.md) documents Gold preparation. With the
pinned TripWorld raw files under `data/tripworld/`, its commands are:

```sh
python -m ml.data_pipeline
python -m ml.features.build_locality_features --val-fold 0
python -m ml.retrieval.baseline_popularity --val-fold 0 --top-k 100
```

Do this in an isolated checkout. Regenerating feature files invalidates old run
hashes; keep an existing matched bundle intact. None of these commands retrains
the saved Two-Tower checkpoint.

Install the ML dependencies in a Python environment (CPU PyTorch is sufficient).
From the repository root:

```sh
python -m ml.retrieval.encode_pois_benchmark --skip-benchmark --chunk-size 20000 --batch-size 128
```

This uses BAAI/bge-small-en-v1.5 to produce `poi_embeddings.npy` and
`poi_embedding_ids.parquet` in `data/gold/`. Intermediate chunks are resumable;
keep the same source data, encoder, and chunk size when resuming. GPU is optional.

## Export hybrid candidates

The following runs the actual request-time Two-Tower + popularity + semantic
retriever, with unchanged fusion settings. It produces a per-fold local sample
for an integration run; omit `--trips-per-fold` for all eligible trips.

```sh
python -m ml.retrieval.export_hybrid_bundle \
  --dataset-revision 254f142dfef42104783754019f7b7f4cfbf8d9a8 \
  --encoder-version BAAI/bge-small-en-v1.5@5c38ec7c405ec4b44b94cc5a9bb96e735b38267a \
  --trips-per-fold 2000
```

Outputs:

- `data/gold/candidates_hybrid_top100_fold0.parquet`: real candidate rows, not a
  saved model. Each row identifies a trip/place and contains retrieval scores.
- `data/hybrid-serving/hybrid.manifest.json`: checksums, scope, fusion settings,
  and relative paths that bind the retriever to its data and candidate export.
- A byte-for-byte copy of the existing Two-Tower checkpoint in that directory.

The exporter uses the online retriever so eligibility, selected-history handling,
and visited-place exclusion match live requests. It does not train Two-Tower.
The existing checkpoint predates detailed input-hash provenance; its historical
quality numbers are not validation of this newly assembled snapshot.

## Matching ranking run

Use the existing LightGBM training code with the hybrid candidate file and
matching Gold tables. Keep month and home/prior-travel features because the
planner now collects them. An existing popularity-trained ranker is not relabeled
as hybrid. Compare retrieval and ranking on the same held-out sample, and label
sampled diagnostic results separately from a full benchmark.

After encoding, `python scripts/build_local_hybrid.py` runs the export, the
existing LightGBM trainer, and the sampled evaluation in order. Its logs and
`hybrid-build-status.json` live under ignored `data/`. The Two-Tower checkpoint
is copied byte-for-byte. A new ranking run uses the existing algorithm and feature
contract; no required input is removed to accommodate the UI.

## Run the app

After generating the assets, start the local API from the repository root:

```sh
export TRIPWORLD_RANKER_RUN_DIR="$PWD/data/hybrid-ranking-run"
export TRIPWORLD_GOLD_DIR="$PWD/data/gold"
export TRIPWORLD_HYBRID_MANIFEST="$PWD/data/hybrid-serving/hybrid.manifest.json"
export TRIPWORLD_PLACES_DB="$PWD/data/backend/places.sqlite"
export ITINERARY_SIGNING_KEY="$(python -c 'import secrets; print(secrets.token_hex(32))')"
OMP_NUM_THREADS=1 OPENBLAS_NUM_THREADS=1 MKL_NUM_THREADS=1 \
  python -m uvicorn backend.main:app --host 0.0.0.0 --port 8130
```

In another terminal, run `MODEL_API_URL=http://127.0.0.1:8130 npm run build`
and `MODEL_API_URL=http://127.0.0.1:8130 npm run start -- --port 3030`
from `frontend/`. For an extracted bundle, use its corresponding absolute paths
instead of the generated `data/` layout. Set
`MODEL_API_URL` for the Next.js server. Both recommendations and explicit feedback
requests carry `dest_month` (1–12) and `home_region_id` (canonical region ID).
The sample trip visibly selects June and London. Empty trips require the user
to make these selections before searching.

`/ready` must perform a trained prediction with valid context. Missing context
on a warm hybrid request returns 422. Unknown regions and invalid months are
rejected. Accepted feedback is signed for the exact month/home/history/session.
Gemini remains limited to explicit Generate/Update actions.

No Render/Vercel deployment or paid capacity change is part of this local work.
See [verified results and limitations](HYBRID_LOCAL_REVIEW.md) and the
[desktop/mobile recordings](demos/hybrid/README.md).

## Portable local handoff

After the full hybrid run passes readiness, package its inference files and
catalogs together without changing either saved model:

```sh
python -m backend.package_hybrid_bundle --output data/tripworld-hybrid-local-v1.tar.gz
```

The packager validates actual inference and the search/POI projection first. It
includes saved models, semantic vectors and their IDs, place data/statistics,
both SQLite catalogs, upstream provenance, setup notes, and a file inventory.
The archive checksum and inventory are also written beside it. Raw trip/user
tables, training labels, virtual environments, API keys, and signed feedback
tokens are excluded. Verify a fresh extraction before sharing the artifact.

## Repeat local checks

`frontend/tests/hybrid.e2e.cjs` exercises real responses on desktop/mobile,
month/home selection and resets, unchanged-editor/dialog persistence, and
park-versus-museum personalization. Set `QA_BASE_URL`, `QA_MODEL_VERSION`, and
`QA_OUTPUT_DIR` when running it. The recorder never replaces model responses.
Set `QA_RECORD_DEMO=1` to pause at each completed scenario for a viewable recording.
Generation without votes needs a signing key but no Gemini call.

For API concurrency checks:

```sh
python scripts/stress_local_hybrid.py --model-version lgbm_hybrid_local_v1 \
  --history-file docs/demos/hybrid/history.json
```

The history JSON contains public POI examples for repeatable local checks, not
user accounts or recorded private travel histories. Stress and browser results
must identify which actual model was loaded; early input/UI checks against the
popularity diagnostic do not establish hybrid serving success.
