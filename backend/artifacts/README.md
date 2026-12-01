# Destination catalog release files

- `tripworld_destinations.sqlite`: read-only destination data used by FastAPI.
- `tripworld_destinations.manifest.json`: a small source/checksum record for review
  and release verification; `_purpose` explains the JSON. The server does not read it.
- `tripworld_provenance.zip`: unmodified upstream README, release manifest, and
  original build scripts, preserved to meet TripWorld's redistribution terms.
  FastAPI never executes these scripts. `ABOUT_THIS_ARCHIVE.txt` explains the contents.

The upstream JSON inventory remains unchanged. Its purpose is documented in the
archive notice rather than by editing the original file or inserting invalid JSON comments.
TripWorld is for non-commercial research; keep this archive with the database.
