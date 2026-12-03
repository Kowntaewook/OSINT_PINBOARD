# Project Memory

## Hot Memory

- [constraint][refs:1][last_referenced:2026-12-03][last_verified:2026-12-03] GUI is deferred; the current product surface is the local CLI and REST API. Evidence: PRODUCT.md and README.md.
- [decision][refs:1][last_referenced:2026-12-03][last_verified:2026-12-03] A searched username is a query subject; GitHub and GitLab profiles are separate URL-valued entities with independent review states. The same username across services does not establish one identity. Evidence: osint_pinboard/providers.py, osint_pinboard/subjects.py, tests/test_backend.py.
- [decision][refs:2][last_referenced:2026-12-03][last_verified:2026-12-03] OCR place lookup runs only when the operator requests it, sends OCR phrases rather than the photo to Wikipedia, and stores sourced coordinates as unreviewed clues. GeoCLIP distance is recorded regardless of lookup order and refreshed for unreviewed clues after re-prediction; reviewed clues keep their evidence unchanged. A distance is not confirmation of camera position. Reanalysis keeps reviews. Evidence: osint_pinboard/clues.py, osint_pinboard/service.py, README.md, tests/test_backend.py.
- [decision][refs:1][last_referenced:2026-12-03][last_verified:2026-12-03] An omitted lookup source list selects applicable defaults; an explicitly empty list is rejected before any external lookup. This avoids unintended disclosure of the lookup subject. Evidence: osint_pinboard/api.py, osint_pinboard/service.py, tests/test_backend.py.
- [constraint][refs:1][last_referenced:2026-12-03][last_verified:2026-12-03] On POSIX systems, case data is private to the local owner: dedicated data and uploads directories use mode 0700, and SQLite database and sidecars use 0600 even when reopening an existing directory. Evidence: osint_pinboard/db.py, tests/test_backend.py.

## Warm Memory

## Cold Memory

## Archived Decisions
