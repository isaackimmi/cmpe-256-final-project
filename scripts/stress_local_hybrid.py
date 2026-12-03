"""Exercise a running local model API; save latency and correctness evidence.

No provider calls, fake scores, or retries hide failures. The stress workload
alternates two real histories, two destinations, and months at 1/4/8 concurrency.
"""

import argparse
import asyncio
import json
from pathlib import Path
import statistics
import time

import httpx

PARKS = ["foursquare:4d52bfb4e02754813108b8b6", "foursquare:4b7ffcd1f964a520e94830e3"]


async def stress(url: str, model: str, output: Path, history_file: Path):
    history = json.loads(history_file.read_text())
    culture = [place["id"] for place in history[2:]]
    if not culture:
        raise ValueError("History file must include park and culture POIs.")
    cases = [{"tripworld_region_id": region, "visited_place_ids": visits,
              "dest_month": month, "home_region_id": "Q84"}
             for region in ("Q35765", "Q60") for visits in (PARKS, culture) for month in (1, 6)]
    async with httpx.AsyncClient(base_url=url, timeout=90) as client:
        ready = await client.get("/ready")
        ready.raise_for_status()
        assert ready.json()["model_version"] == model
        references = []
        for case in cases:
            response = await client.post("/recommendations", json=case)
            response.raise_for_status()
            body = response.json()
            assert body["model_version"] == model
            assert len(body["results"]) == len({p["id"] for p in body["results"]}) == 10
            assert all(p["tripworld_region_id"] == case["tripworld_region_id"] for p in body["results"])
            assert set(case["visited_place_ids"]).isdisjoint(p["id"] for p in body["results"])
            references.append(body)

        reports = []
        for concurrency in (1, 4, 8):
            semaphore = asyncio.Semaphore(concurrency)

            async def request(i):
                async with semaphore:
                    started = time.perf_counter()
                    response = await client.post("/recommendations", json=cases[i % len(cases)])
                    response.raise_for_status()
                    assert response.json() == references[i % len(cases)], "Concurrent request changed a user's results"
                    return time.perf_counter() - started

            started = time.perf_counter()
            durations = await asyncio.gather(*(request(i) for i in range(48)))
            assert max(durations) < 45, "Local serving exceeded the frontend browsing timeout"
            ordered = sorted(durations)
            reports.append({"concurrency": concurrency, "requests": len(durations), "failures": 0,
                            "median_seconds": statistics.median(durations), "p95_seconds": ordered[int(.95 * (len(ordered)-1))],
                            "max_seconds": max(durations), "total_seconds": time.perf_counter()-started})
            print(json.dumps(reports[-1]), flush=True)
        for invalid in ({"dest_month": True}, {"dest_month": 13}, {"home_region_id": "unknown"}):
            response = await client.post("/recommendations", json={**cases[0], **invalid})
            assert response.status_code == 422
        # Exercise the real public catalog at the supported history limit.
        catalog_ids = []
        for offset in range(0, 500, 100):
            response = await client.get("/places/search", params={"limit": 100, "offset": offset})
            response.raise_for_status()
            catalog_ids.extend(place["id"] for place in response.json()["items"])
        assert len(set(catalog_ids)) == 500
        started = time.perf_counter()
        large = await client.post("/recommendations", json={**cases[0], "visited_place_ids": catalog_ids})
        large.raise_for_status()
        assert large.json()["model_version"] == model
        assert len(large.json()["results"]) == 10
        assert set(catalog_ids).isdisjoint(place["id"] for place in large.json()["results"])
        large_seconds = time.perf_counter() - started
        assert large_seconds < 45
        oversized = await client.post("/recommendations", json={**cases[0], "visited_place_ids": [*catalog_ids, catalog_ids[0]]})
        assert oversized.status_code == 422
        output.parent.mkdir(parents=True, exist_ok=True)
        output.write_text(json.dumps({"model_version": model, "real_model": True,
                                      "provider_calls": 0, "validation_checks": 4,
                                      "history_boundary": {"accepted": 500, "rejected": 501,
                                                           "large_history_seconds": large_seconds},
                                      "warmup_requests": len(cases), "stress": reports}, indent=2) + "\n")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--url", default="http://127.0.0.1:8128")
    parser.add_argument("--model-version", required=True)
    parser.add_argument("--history-file", type=Path, required=True)
    parser.add_argument("--output", type=Path, default=Path("data/hybrid-stress.json"))
    args = parser.parse_args()
    asyncio.run(stress(args.url, args.model_version, args.output, args.history_file))
