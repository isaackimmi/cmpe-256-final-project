# Destination catalog build tools

This is the offline/reproducibility companion to PR #16. It is stacked on that
PR's branch and should follow it into `main`. It adds no API routes, model
inference, name-language filters, or changes to the destination data.

## What each file is for

| File | Purpose |
| --- | --- |
| `scripts/build_tripworld_catalog.py` | Build the pinned destination SQLite export and publish it only after validation. |
| `scripts/verify_tripworld_catalog.py` | Independently compare the export with its source IDs/aliases in a fresh process. |
| `scripts/requirements-catalog.txt` | Packages for building and executing the notebook; not backend serving dependencies. |
| `notebooks/04_destination_catalog.ipynb` | Run the builder, show searches, verify repeated-build equality, and package a download. |
| `reports/tripworld_catalog_profile.json` | Generated source counts, duplicate/conflicting labels, and missing joins. |
| `reports/tripworld_catalog_manifest.json` | Generated full build record: source/output checksums, revision, versions, and sizes. |
| `reports/tripworld_catalog_validation.json` | Generated checks, real search results, and measured local latency. |
| `reports/tripworld_catalog_audit.json` | Generated export decisions/counts with nested profile, validation, and reproducibility evidence. |
| `reports/tripworld_catalog_summary.md` | Human-readable view of the generated evidence. |
| `tests/test_catalog_export.py` | Verify that a failed validator cannot replace the previous artifact. |

The Python scripts have purpose docstrings. Each of our JSON reports contains a
`_purpose` string, emitted by its generator so the explanation survives reruns.
JSON does not support comments: these are ordinary descriptive fields, not
invalid `//` comments. The reports are not API settings, model inputs, or code
executed by the backend. They are retained here for review and reproducibility.

The compact runtime manifest in `backend/artifacts/` belongs to PR #16; it is
different from the detailed build manifest under `reports/`. Upstream scripts and
the upstream release manifest remain unmodified inside PR #16's provenance ZIP.
Their purpose is explained by that archive's notice and original README.

## Reproduce locally or in Colab

From the repository root using Python 3.12:

```sh
python3.12 -m venv .venv-catalog
.venv-catalog/bin/pip install -r scripts/requirements-catalog.txt
.venv-catalog/bin/python scripts/build_tripworld_catalog.py
.venv-catalog/bin/python -m unittest discover -s tests -p test_catalog_export.py -v
```

Or open `notebooks/04_destination_catalog.ipynb` and run all cells. In Colab, set
`REPO_REF` to this published branch, or upload the repository, until it is merged.
The notebook rebuilds twice and requires equal logical records and counts.
It was executed locally with a Python kernel; no Google-hosted Colab session is
claimed by the saved outputs.

Only travel destination IDs/counts, region labels, and the metro mapping are read
from pinned TripWorld revision `254f142dfef42104783754019f7b7f4cfbf8d9a8`.
No POIs, Google categories, or reviews are read. Downloaded source files and
original provenance are cached under ignored `data/tripworld/`; the build does
not recreate thousands of upstream source lines in the backend tree.

The pinned build should reproduce PR #16's bundled database exactly. Changing
the source revision or database schema is a separate artifact release: refresh
and review the runtime checksum manifest and provenance ZIP together with the
new database. The source-data alias caveat documented in `backend/README.md`
remains unchanged; successful checks prove source consistency, not geographical
correctness or recommendation-model coverage.
