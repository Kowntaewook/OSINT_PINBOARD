# OSINT Pinboard

OSINT Pinboard is a local investigation workspace. An investigator creates a case, records public-source findings with their source and capture time, and reviews image-location candidates without treating an automated guess as a confirmed place.

## Current scope

- Python service, CLI, and local REST API. The graphical interface is deferred at the user's request.
- Public-source lookups for domains, IP addresses, email domains, and GitHub/GitLab usernames.
- Photo ingestion, metadata and OCR extraction, optional GeoCLIP predictions, optional local Florence-2 visual clues for text, signs and building regions, operator-initiated Wikipedia place lookup from OCR text or model-suggested landmark names, manual location candidates, and review decisions.
- SQLite case storage and portable JSON/ZIP exports.

## Assumptions

- The application runs on the investigator's own computer and binds its API to loopback.
- External source queries and optional image-model setup are initiated by the operator. Photo pixels are processed locally; a place-name search transmits only extracted phrases when requested.
- A model score is a ranking signal. Human review determines whether a location is accepted.
