# Deployment performance benchmark

One warm Uvicorn worker serving the real popularity and LightGBM diagnostic measured **108.7 ms p50 and 123.4 ms p95** for serial recommendations. At eight requests in flight, p95 was **1.06 s**. Startup and load reached **1,302 MiB peak RSS** in this audit. [Raw benchmark output](/tmp/tripworld-final-audit.5XpPn2/evidence/performance.json)

## Test environment and method

- AMD Ryzen 7 5800XT, eight physical cores and 16 logical CPUs, 15 GiB RAM visible to Ubuntu 24.04.4 on WSL2, kernel `6.6.87.2-microsoft-standard-WSL2`, with the working tree and artifacts on ext4.
- Python 3.12.3, FastAPI 0.165.0, Uvicorn 0.54.0, HTTPX 0.28.1, LightGBM 4.7.0, scikit-learn 1.9.1, DuckDB 2.0.1, pandas 3.1.2, NumPy 2.5.5, PyArrow 26.0.1, joblib 1.6.0. The loaded model used four LightGBM jobs. The worker used `OMP_NUM_THREADS=4`, `OPENBLAS_NUM_THREADS=1` and `MKL_NUM_THREADS=4`.
- One worker and a loopback HTTPX client with keep-alive. Three new processes used all 16 visible logical CPUs. A fourth was pinned with `taskset -c 0,2`, one logical CPU from each of two physical cores. The affinity test shares the same host and memory.
- Startup wall time was measured from process launch until the first successful `/health` poll with 25 ms polling intervals. The following real recommendation confirmed model availability. The OS filesystem cache was warm from prior reads. These are process starts and exclude infrastructure provisioning.
- After 12 warm-up requests, warm groups cycled real New York nature, culture, commerce and viewport requests. Requests were issued in batches with a fixed maximum in flight. Percentiles are linear sample percentiles, and throughput includes batch completion gaps. The setup probe and warm-up are excluded. Individual phase timings came from scratch wrappers around the actual callables. The full-payload tracing used for the examples was disabled during performance runs.
- Feedback groups use real recommendation assets and a zero-network-delay Gemini HTTP mock. Feature assembly, model scoring, provider-response validation, token operations and ranking ran normally. Live Gemini, an external network and the Next.js proxy are outside these latency measurements. The browser used the proxy separately. [Model and runtime setup](15_DEPLOYMENT_GUIDE.md) · [Benchmark driver](/tmp/tripworld-final-audit.5XpPn2/bench_http.py)

## Artifact sizes

| Runtime file | Bytes |
| --- | ---: |
| `popularity-run/manifest.json` | 4,316 |
| `popularity-run/ranker.joblib` | 2,072,510 |
| `pois_clean.parquet` | 37,915,713 |
| `feat_poi_stats_fold0.parquet` | 21,544,813 |
| `tripworld_destinations.sqlite` | 425,984 |
| `places.sqlite` | 156,106,752 |
| **Total** | **218,070,088 (207.97 MiB)** |

The offline candidate file is 424,563,458 bytes. The archived popularity and LambdaRank predictions are 199,762,346 and 235,769,181 bytes, respectively. The historical Two-Tower checkpoint is 4,943,657 bytes, its scoped vectors are 48,333,440 bytes and its ordered ID Parquet is 627,055 bytes. These evaluation-only files are outside the measured serving set.

## Startup and memory

| Run | Process to health (s) | Validated joblib and manifest (ms) | Adapter bundle (s) | Autocomplete comparison (s) | First real request (ms) | RSS at ready (MiB) | Peak RSS (MiB) |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Native 1 | 8.683 | 9.12 | 5.889 | 1.683 | 283.2 | 958.8 | 1,294.4 |
| Native 2 | 8.487 | 9.24 | 5.683 | 1.696 | 288.0 | 945.8 | 1,274.7 |
| Native 3 | 8.542 | 9.24 | 5.803 | 1.672 | 274.8 | 964.0 | 1,299.8 |
| Two cores | 8.870 | 11.31 | 5.889 | 1.886 | 325.4 | 965.6 | 1,302.2 |

Across the native starts, POI and stats loading with integrity checks took 3.366–3.574 s. Preparing the in-memory ranker, category supply and popularity tables took 2.306–2.336 s. The model pickle is a small fraction of startup time. At the end of the sustained workload, native run 3 used 904.4 MiB RSS, and the two-core run used 1,073.0 MiB RSS. RSS and high-water values came from `/proc/<pid>/status`. The high-water mark covers the full process lifetime.

## Warm recommendation performance

| Worker affinity | Max in flight | Samples | HTTP p50 / p95 (ms) | Requests/s |
| --- | ---: | ---: | ---: | ---: |
| Native | 1 | 100 | 108.663 / 123.407 | 8.954 |
| Native | 4 | 120 | 397.551 / 532.406 | 7.901 |
| Native | 8 | 120 | 814.786 / 1,058.300 | 7.545 |
| Native | 16 | 128 | 1,556.931 / 2,080.431 | 7.608 |
| Two cores | 1 | 80 | 168.928 / 185.007 | 5.811 |
| Two cores | 8 | 80 | 946.448 / 1,396.601 | 5.758 |

Stage timings below are measured inside the worker. Parallel work and per-request scheduling affect the high-concurrency rows, so summing phase percentiles does not yield end-to-end percentiles.

| Phase | Native serial p50 / p95 (ms) | Native at eight p50 / p95 (ms) |
| --- | ---: | ---: |
| Resolve submitted history | 11.793 / 18.682 | 106.004 / 116.422 |
| Stage 1 retrieval | 0.781 / 0.938 | 21.164 / 39.233 |
| Stage 2 feature rows | 9.956 / 10.702 | 191.840 / 261.391 |
| Stage 2 score prediction | 1.442 / 1.583 | 7.620 / 10.728 |
| Model contribution explanations | 61.299 / 74.660 | 63.271 / 76.401 |
| Model lock wait | 0.002 / 0.002 | 225.077 / 469.316 |
| Full adapter scoring and hydration | 105.202 / 120.038 | 794.989 / 1,051.961 |
| FastAPI processing to ASGI response start | 106.968 / 121.745 | 808.902 / 1,054.628 |

## Feedback and the popularity-only path

| Serial case | Samples | HTTP p50 / p95 (ms) | Provider calls |
| --- | ---: | ---: | ---: |
| One known, same-destination visit with no usable Stage 2 history | 40 | 33.973 / 49.694 | 0 |
| Explicit changed votes | 40 | 123.935 / 149.322 | 40 mock calls |
| Explicit unchanged accepted votes | 40 | 110.908 / 132.237 | 0 |
| Browsing with a signed context | 40 | 110.238 / 128.047 | 0 |

Feedback ordering itself took 0.076 ms p50 and 0.093 ms p95 in the changed-vote group. The handler re-scored the full model pool for all three feedback modes. All 788 measured HTTP calls returned 200.

## Deployment implications

Use **one backend worker with at least 2 GiB RAM and two dedicated logical CPUs** as a starting point for diagnostic staging. Peak RSS was about 1.27 GiB and the two-core run delivered 5.81 requests/s serial and 5.76 requests/s at eight in flight. Plan capacity with the target p95 and traffic pattern. The branch's 512 MB Render setting is below the observed RSS. Render lists a two-CPU, 4 GB web-service tier. Size additional workers using per-worker measurements, and run a soak test on the actual target before selecting a public concurrency limit. [Render Blueprint](../../../render.yaml) · [Render compute limits](https://render.com/docs/compute-plans)

LightGBM contribution prediction consumed approximately 56% of serial HTTP p50. At eight in flight, model-lock waiting reached 469 ms p95 and throughput declined. Profile explanation calculation for the final selected results and whether an immutable candidate pool can be reused across viewport requests. Startup optimization belongs in Parquet loading and in-memory table construction before tuning pickle loading. Preserve a real-ID readiness check. The Next.js proxy budget is ten seconds and Gemini's handler budget is eight seconds. Measure the combined path with live provider latency under load before relying on those budgets. [Proxy timeout](../../../frontend/lib/proxy.ts) · [Feedback provider](../../../backend/services/agent.py)

## Exact replay

The benchmark runtime wrapper, driver, environment file, scenario requests, per-request timings and RSS snapshots are in the scratch directory below. The wrapper observes the serving adapter and intercepts only the outbound Gemini call. Repeat in an idle environment with a fresh output directory and the recorded `scenario-http.json` file. The driver loads the saved artifacts.

```sh
cd /tmp/tripworld-final-audit.5XpPn2/repo
source /tmp/tripworld-final-audit.5XpPn2/audit_env.sh
RUN_PROBE="$(mktemp -d /tmp/tripworld-perf-replay.XXXXXX)"
mkdir -p "$RUN_PROBE/evidence"
ln -s "$QA_ROOT/repo" "$RUN_PROBE/repo"
cp "$QA_ROOT/evidence/scenario-http.json" "$RUN_PROBE/evidence/"
QA_ROOT="$RUN_PROBE" "$ML_PY" "$QA_ROOT/bench_http.py"
```
