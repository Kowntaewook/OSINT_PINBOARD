# Preregistered street photo location evaluation

Registered 2026-12-03, before running either split through GeoCLIP or another model.

## Source and scope

- Source: [OSM-Europe-1k](https://huggingface.co/datasets/lebfla11/osm-europe-1k), revision `88eea88e54483bb8573692ca9bf0ed1218762586`, CC BY-SA 4.0. Its `metadata.csv` SHA-256 is `cebb8a4a7f18038664d16e21ed512a6deaf980796aab302a0c250fe309eb4184`.
- The target is the **camera position** in dataset metadata, not the photographed building. The selected image is supplied as a JPEG without EXIF; predictions must use visual content only.
- This is a street-level, Europe-heavy public-image cohort. It cannot establish accuracy on interiors, nature, night photos, non-European locations, or unseen training data. Possible pretraining overlap is unknown.
- The repository stores metadata and hashes, not the photographs. Source attribution and license remain attached to each manifest row.

## Fixed selection and splits

Run `scripts/prepare_street_benchmark.py select` against exactly the pinned `metadata.csv`. Sort the 1,000 rows by SHA-256 of `osint-pinboard-street-v1:` plus `osv5m_id`; take the first 120 valid coordinates with no earlier selected camera point within 0.5 km. Alternate sorted accepted rows into 60 `development` and 60 `final` entries. Do not change the selection, labels, exclusions, or final split after seeing predictions. A missing or corrupt image is an evaluation error, not a replacement opportunity. `pin` records original and EXIF-free input hashes and dimensions before inference.

## Primary metrics and acceptance gate

For each photo, compare camera coordinates with the first GeoCLIP candidate and the closest of five **unique** coordinates. Count an empty response or runtime error as a miss in all hit rates. Report counts and rates for top-1 and top-5 within 1, 25, and 200 km, plus the number and rate of top-1 errors over 1,000 km. Report median and 90th percentile **only among returned predictions**, explicitly labeling their denominator. Report empty/error counts and country counts. Every percentage uses all 60 rows of its split unless stated otherwise. Keep raw per-photo distances and candidates.

The product-level location quality gate for this cohort is: top-1 within 25 km at least 70%, top-5 within 25 km at least 85%, top-1 over 1,000 km at most 5%, and empty+error at most 2%. These are required simultaneously on the final split. Passing would support only the stated street-photo cohort, not automatic confirmation of an individual location. Any failure retains GeoCLIP as **unverified candidate generation**; no automatic location confirmation or probability label is allowed. A separate human review remains required even if the gate passes.

Use development results to choose any model or abstention rule. Freeze that choice before the one final evaluation. If a replacement model is compared, run it on the same inputs with its license and installation constraints documented. Repeated outputs from the same image/model are one evidence source, never independent votes. EXIF camera coordinates and Wikipedia article coordinates retain their different meanings.
