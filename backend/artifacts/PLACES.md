# Past-place catalog release

`places.manifest.json` pins the compressed release URL, both SHA-256 hashes,
sizes, row count, build revision, and input hashes. Its `_purpose` describes how
the installer uses it. The 149 MiB SQLite database is distributed as a release
asset instead of being checked into Git. Installation then builds version 2
search indexes from this checksum-verified source. The indexed file is larger
than the release database; source hashes still describe the original release,
not the derived indexed file. Its metadata records `installed_source_sha256`
and `search_index_version` for cache validation.

`backend.install_place_catalog` installs it for the local launcher and Render
build, using only Python's standard library. Installation is atomic: interrupted
downloads, corrupt archives, wrong checksums, wrong counts, and failed integrity
checks leave the previous database intact. Matching cached files work offline.
Index builds and integrity checks finish in a private temporary database before
atomic replacement. A matching legacy release already on disk can be upgraded
without downloading it again. A cache with another source hash is reinstalled.
The default Render build needs no new release upload or configuration changes.

The release contains 535,862 places from the 687,173-row cleaned POI catalog.
The merged `backend.place_catalog` exporter keeps recommendable places with
nonblank IDs/names/regions and valid coordinates. Names are not restricted to
ASCII. Neither the cleaning pipeline nor export eligibility was changed here.

Reproduce in the ML environment using the input files matching the manifest:

```sh
python -m ml.data_pipeline
python -m backend.place_catalog build
```

The release includes the unmodified upstream documentation/provenance archive.
TripWorld is for non-commercial research; keep those notices with redistributed
copies. When publishing a new cleaned data version, rebuild the database and
publish a new version, then update the manifest and verify installation/search.
The deployment never rebuilds ML data or retrains models.
