# Model readiness report

**Decision.** The audited artifacts are insufficient for production model-backed recommendations. The tracked Two-Tower checkpoint is usable for offline replay with historical inputs. The tracked LightGBM joblib fails the active loader and is missing feature-fold provenance. A newly verified Stage 2 bundle and an explicit online Stage 1 feature contract are necessary. Use the verified `model_integration` base at `e137ff7621da3f8008305b20b7b497a4dd1cc907`. [Integration base evidence](02_BRANCH_AND_PR_ANALYSIS.md) · [Loader and asset checks](05_MODEL_ARTIFACT_INVENTORY.md)

## Readiness by serving option

| Option | Verified capability | Release blocker |
| --- | --- | --- |
| Destination popularity | The current real fold-0 baseline reproduces `0.69000` Recall@100 and `0.26980` NDCG@10. It can supply a reproducible Stage 1 comparator and a separately identified staging mode. | The existing exporter is batch-oriented. An online catalog/priors adapter still needs validated eligibility, ID coverage and a defined source version. This mode uses population priors. |
| Semantic-only retrieval | The public BGE encoder and repository FAISS path ran on real examples. The fixed regional replay produced `0.07410` Recall@100. | The replay offers weak quality relative to current popularity on the same queries. A complete matched asset set and broader evaluation are required before selecting a semantic-only mode. |
| Tracked Two-Tower plus RRF | The checkpoint strictly loaded on CPU and ranked real destinations. The historical stats reproduce its saved normalization and vocabulary. On the four-destination replay, Two-Tower achieved `0.49083` Recall@100 and hybrid reached `0.48978`. | Missing full serving vectors and release manifest, an old stats filename in the loader, old raw popularity inputs, and no trained semantics for planner-missing home/travel or month. The current stats shift three model inputs. Serving them by changing the path alone would change the model's input distribution. |
| Tracked legacy LightGBM | The file can be parsed in its audited environment. The exact numeric feature list is known. | Current loader rejection, six legacy-only features and missing evaluation fold. The old feature definitions and early-stopping protocol also need a new quality review. Retain it for historical attribution. |
| Reported current-format popularity or hybrid LightGBM | The repository can assemble compatible features and publish a validated run bundle, and older reports give metrics for prior runs. | The trained binaries, input hashes and matching predictions were unavailable. No actual Stage 2 lift was reproduced in this phase. Evaluate any recovered bundle under the approved planner-shaped holdout before selecting it. |

[Full and scoped results](06_MODEL_EVALUATION_REPORT.md) · [Current input coverage](07_ONLINE_FEATURE_COMPATIBILITY.md)

## Exports and retraining decisions

| Item | Regeneration or fitting decision |
| --- | --- |
| Canonical catalog, Gold tables, city supply and fold stats | Regenerable from the pinned raw data and producer revision. The current fold-0 build, POI identities and counts passed the audit. Export versioned serving projections and explicitly recorded time and fold policies. Byte hashes may differ when writer versions or layout change, so a fitted artifact should identify the exact inputs it expects. |
| Popularity candidates and scores | Regenerable without fitting. Keep training-user counts and the destination-local tie rules. Materialize a per-destination membership/score asset or implement equivalent request-time selection. The Stage 2 benchmark must use the same candidate keys as its Stage 1 comparison. |
| BGE embeddings, ordered IDs, per-region vectors and index | Regenerable without fitting from a pinned encoder, text construction, catalog and feature snapshot. The isolated audit proved this for a regional cohort. Export full coverage for supported destinations plus eligible history POIs. Preserve ID alignment and matrix shape, normalization and checksums. Exact inner-product scoring can use item-vector shards. A persisted FAISS index is useful for the standalone semantic mode and optional for exact PyTorch retrieval. |
| Two-Tower checkpoint | Reuse is feasible for a historical replay with the reconstructed old stats. The proposed production contract uses fold-/time-safe priors and planner-shaped context. The existing checkpoint has no validated behavior under that contract, and its saved stats confirm a mismatch with the current table. Prefer a compatible teammate export with evidence. Otherwise fit a replacement if the corrected priors or request inputs change its semantics, and rerun same-cohort retrieval metrics. |
| Stage 2 LightGBM | If a current-format, mode-matched and provenance-complete checkpoint can be recovered, run strict loader, feature parity and quality gates first. Absent a compatible export, fitting is necessary. The legacy file cannot be migrated by changing the feature list, supplying an inferred fold or renaming the file. The joblib trained trees require the original features. |
| Home/prior-travel status, month and history timing | The current HTTP contract cannot recover these values from place IDs. For Stage 2, prefer an initial fit without unavailable `dest_month` and `user_prior_travel_cat_visits`, or a validated training design with explicit missing values and matching request-time semantics. For Two-Tower, either collect the agreed context or train for a supported unknown-home/month representation. Construct historical inputs using individual event times before the evaluation decision point. |

## Evidence required before fitting

1. **Person 1 and backend owner** agree on the decision timestamp, canonical POI and destination releases, and eligible request history. Generate a user-disjoint, prediction-time cohort with train-only as-of priors and report the slices affected by the cutoff and UI history eligibility. Preserve Foursquare POI identity and canonical region IDs. Verify autocomplete, retrieval, and ranker ID joins against the same catalog. [Leakage results](06_MODEL_EVALUATION_REPORT.md#leakage-checks)
2. **Person 2** provides the Stage 1 mode and a request-compatible contract for history aggregation, missing metadata, item score, candidate membership and tie order. Use corrected fold-specific features and version the encoder, embeddings, ordered POI map, item vectors or index, vocabulary, normalization, and RRF settings. Cross-fit the supervised retrieval and any label-derived fitting priors for Stage 2 training users. Freeze the official outer test fold. Export candidate rows for fitting and evaluation with generation provenance. [Typical hybrid inputs](07_ONLINE_FEATURE_COMPATIBILITY.md#current-lightgbm-input-matrix)
3. **Person 3** audits the candidate export before fitting. As a proposed first experiment, hold Stage 1 popularity fixed and compare a planner-shaped LambdaRank fit against the Stage 1 score on those exact candidates. Add the matched hybrid pair after Person 2's handoff. Use the current versioned serializer and measure NDCG@10, Recall@10/100, Precision@10, hit rate, MRR, and candidate coverage. Evaluate supported region, short-history and missing-context slices. Agree on primary quality and coverage gates before evaluating the outer holdout. Use a separate user-disjoint development split or a fixed training budget for tuning. [Trainer and bundle](../train_ranker.py#L348) · [Paired evaluator](../benchmark.py#L17)

The following commands are proposed for an approved, matched popularity run. Set `MATCHED_GOLD`, `CANDIDATES`, `DATASET_REVISION` and a fresh `RUN_DIR` to verified values. The existing retrospective exports used by this audit do not meet the prediction-time gate.

```bash
python -m ml.ranking.train_ranker --audit-only --gold-dir "$MATCHED_GOLD" \
  --candidates "$CANDIDATES" --val-fold 0 --threads 4 --memory-limit 2GB \
  --exclude-features dest_month user_prior_travel_cat_visits
python -m ml.ranking.train_ranker --gold-dir "$MATCHED_GOLD" \
  --candidates "$CANDIDATES" --val-fold 0 --name lgbm_planner_popularity_v1 \
  --threads 4 --memory-limit 2GB --dataset-revision "$DATASET_REVISION" \
  --exclude-features dest_month user_prior_travel_cat_visits --run-dir "$RUN_DIR"
python -m ml.ranking.benchmark --gold-dir "$MATCHED_GOLD" --run-dir "$RUN_DIR"
```

No model was fit in this audit. The reproduced inputs and metrics can serve as diagnostics while the owners agree on the prospective training and evaluation inputs.

## Release gates

- **Bundle integrity.** Publish one manifest linking dataset/producer revisions, exact catalog and prior snapshots, supported destinations, neural and ranker artifacts, model versions, ordered features, missing handling, fold and time policy, dependency versions, and checksums. Require strict loader acceptance and fail readiness when required assets are missing or mismatched. The programmatic fallback path must have its own identifiable mode and quality checks if selected. [Existing model validation](../inference.py#L33) · [Serving startup behavior](../serving.py#L164)
- **Feature and quality parity.** Replay a known input through online feature assembly and the offline calculation using the same available history. Assert canonical IDs, feature order, finite scores, matching rows, and stable ranking. Report same-pool Stage 2 deltas on the agreed point-in-time held-out cohort and distinguish historical quality evidence from prospective results. A Stage 2 result requires a verified version and proof the intended artifact actually scored the full pool. [Evaluation limits](06_MODEL_EVALUATION_REPORT.md#stage-2-evidence-and-limits)
- **Online validation.** Add one canonical request retriever and full-pool ranker service at the planned backend boundary in the implementation phase. Test real autocomplete IDs, repeat browsing and accepted feedback, sparse history, unavailable destinations and empty viewports. Verify deployed asset loads, CPU and memory footprint, latency under the proxy's request budget, and safe version transitions. Full application and live provider checks remain separate release work. [Online integration plan](03_INTEGRATION_PLAN.md)
