# Project Memory

## Hot Memory

- [constraint][refs:2][last_referenced:2026-12-03][last_verified:2026-12-03] The product includes a local English browser workspace alongside the CLI and REST API. Preserve its black/red investigation UI and keep external lookups operator-initiated. Evidence: PRODUCT.md, README.md, frontend/src/CommandCenter.jsx, osint_pinboard/api.py.
- [decision][refs:1][last_referenced:2026-12-03][last_verified:2026-12-03] A `person` entity is a name-search subject, not a unique real-world identity. Repeated searches for the same normalized name share one lead set; source profiles and their review states do not establish ownership by a particular person. Evidence: osint_pinboard/subjects.py, osint_pinboard/db.py, frontend/src/CommandCenter.jsx, README.md, tests/test_backend.py.
- [decision][refs:1][last_referenced:2026-12-03][last_verified:2026-12-03] Selecting a location does not automatically request third-party map tiles; the detailed OpenStreetMap map loads only after the operator chooses it and the UI discloses that the candidate area will be requested. Evidence: frontend/src/CommandCenter.jsx, frontend/src/DetailMap.jsx, README.md.
- [decision][refs:1][last_referenced:2026-12-03][last_verified:2026-12-03] A searched username is a query subject; GitHub and GitLab profiles are separate URL-valued entities with independent review states. The same username across services does not establish one identity. Evidence: osint_pinboard/providers.py, osint_pinboard/subjects.py, tests/test_backend.py.
- [decision][refs:3][last_referenced:2026-12-03][last_verified:2026-12-03] Photo place lookup runs only on operator request and sends extracted OCR phrases or plausible model-suggested place names, never the photo, to Wikipedia. At most five distinct phrases are queried; each available source group (photo OCR, visual name, visual OCR) gets a turn before remaining slots favor photo OCR. Article coordinates are unreviewed clues, not camera-position proof. GeoCLIP distance refreshes for unreviewed candidates regardless of lookup order, while reviewed evidence and reanalysis reviews are preserved. Evidence: osint_pinboard/service.py, osint_pinboard/clues.py, README.md, tests/test_backend.py.
- [decision][refs:1][last_referenced:2026-12-03][last_verified:2026-12-03] Visual model clues remain independently reviewable. A location derived from a visual clue exposes the clue's current review status as a derived field; rejecting the source does not silently rewrite the location's evidence or human review. Rejected clues are excluded from later place-name lookup. Evidence: osint_pinboard/db.py, osint_pinboard/service.py, tests/test_backend.py.
- [decision][refs:1][last_referenced:2026-12-03][last_verified:2026-12-03] An omitted lookup source list selects applicable defaults; an explicitly empty list is rejected before any external lookup. This avoids unintended disclosure of the lookup subject. Evidence: osint_pinboard/api.py, osint_pinboard/service.py, tests/test_backend.py.
- [constraint][refs:1][last_referenced:2026-12-03][last_verified:2026-12-03] On POSIX systems, case data is private to the local owner: dedicated data and uploads directories use mode 0700, and SQLite database and sidecars use 0600 even when reopening an existing directory. Evidence: osint_pinboard/db.py, tests/test_backend.py.

## Warm Memory

## Cold Memory

## Archived Decisions
