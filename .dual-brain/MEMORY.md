# Project Memory

## Hot Memory

- [constraint][refs:1][last_referenced:2026-12-03][last_verified:2026-12-03] GUI is deferred; the current product surface is the local CLI and REST API. Evidence: PRODUCT.md and README.md.
- [decision][refs:1][last_referenced:2026-12-03][last_verified:2026-12-03] A searched username is a query subject; GitHub and GitLab profiles are separate URL-valued entities with independent review states. The same username across services does not establish one identity. Evidence: osint_pinboard/providers.py, osint_pinboard/subjects.py, tests/test_backend.py.
- [decision][refs:1][last_referenced:2026-12-03][last_verified:2026-12-03] OCR place lookup runs only when the operator requests it, sends OCR phrases rather than the photo to Wikipedia, and stores sourced coordinates as unreviewed clues. Proximity to a GeoCLIP candidate is recorded as a distance regardless of which lookup ran first, never as confirmation of the camera location. Reanalysis after installing OCR keeps existing reviews. Evidence: osint_pinboard/clues.py, osint_pinboard/service.py, README.md, tests/test_backend.py.

## Warm Memory

## Cold Memory

## Archived Decisions
