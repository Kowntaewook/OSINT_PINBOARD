# OSINT Pinboard

OSINT Pinboard is a local investigation workspace. An investigator creates a case, records public-source findings with their source and capture time, and reviews image-location candidates without treating an automated guess as a confirmed place.

## Current scope

- Python service, CLI, local REST API, and an English browser workspace with a 3D globe, relationship graph, photo evidence, and source activity.
- Operator-initiated public-source lookups for domains, IP addresses, email domains, usernames, and name searches with unreviewed public profile candidates. A name search groups leads by spelling. Separate person records distinguish namesakes. Each person-profile link and public-source relationship claim has independent evidence and review state; people can be linked to another distinct person or a branch-specific place.
- Photo ingestion, metadata and OCR extraction, optional GeoCLIP predictions, optional local Florence-2 visual clues for text, signs and building regions, operator-initiated Wikipedia place lookup from OCR text or model-suggested landmark names, manual location candidates, and review decisions. Investigator-entered shadow measurements can be compared with existing candidates using an explicitly offset capture time.
- SQLite case storage and portable JSON/ZIP exports.

## Assumptions

- The application runs on the investigator's own computer and binds its API to loopback.
- External source queries and optional image-model setup are initiated by the operator. Photo pixels are processed locally; a place-name search transmits only extracted phrases when requested.
- The detailed map requests OpenStreetMap tiles for the selected candidate area only after the investigator chooses to load it.
- A model score is a ranking signal. Human review determines whether a location is accepted.
- A sourced relationship claim verifies what a public source states, not a person's identity or an unobserved friendship. Shadow comparisons only screen candidates under the supplied time, perspective, and ground assumptions; they do not change a location review.
