# OSINT Pinboard

OSINT Pinboard is a local investigation workspace. An investigator creates a case, records public-source findings with their source and capture time, and reviews image-location candidates without treating an automated guess as a confirmed place.

## Current scope

- Python service, CLI, local REST API, and an English browser workspace with a 3D globe, relationship graph, photo evidence, and source activity.
- Operator-initiated public-source lookups for domains, IP addresses, email domains, usernames, and name searches with unreviewed public profile candidates. Selected username variants can be checked against a bounded set of public sites; each check records found, not found, blocked, or unknown. Public X, Instagram, and Facebook profiles can also be imported from native search with an observed source. A name search groups leads by spelling. Separate person records distinguish namesakes. Each person-profile link and public-source relationship claim has independent evidence and review state; people can be linked to another distinct person or a branch-specific place.
- Photo ingestion, metadata and OCR extraction, automatic PLONK predictions when pinned local weights are ready, optional GeoCLIP comparison, optional local Florence-2 visual clues for text, signs and building regions, operator-initiated Wikipedia/OpenStreetMap place lookup and Bluesky place mentions from selected OCR/model phrases, optional Panoramax/MegaLoc street-reference comparison around selected candidates, manual location candidates, and review decisions. Investigator-entered shadow measurements can be compared with existing candidates using an explicitly offset capture time.
- SQLite case storage and portable JSON/ZIP exports.

## Assumptions

- The application runs on the investigator's own computer and binds its API to loopback.
- External source queries are initiated by the operator. Photo pixels are processed locally; a place-name search transmits only selected phrases when requested. Person-name lookup can query a public web index for X, Instagram, and Facebook profile leads when DDGS is installed; these remain unverified and do not use the X API. The optional username checker sends only selected handles and does not infer account ownership from page presence.
- The detailed map requests OpenStreetMap tiles for the selected candidate area only after the investigator chooses to load it.
- A model score is a ranking signal. Human review determines whether a location is accepted.
- A sourced relationship claim verifies what a public source states, not a person's identity or an unobserved friendship. Shadow comparisons only screen candidates under the supplied time, perspective, and ground assumptions; they do not change a location review.
