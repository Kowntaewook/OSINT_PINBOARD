# New locked comparison for street photo model improvement

Registered 2026-12-03 after observing only the 60-image **development** results for PLONK and dense-grid GeoCLIP, before either model sees any `final_v2` image.

## Selection

The [pinned OSM-Europe-1k metadata](street-benchmark-protocol.md) is reused. Exclude all 120 IDs in the old manifest. Sort remaining countries by descending available row count, then country code. For each country, sort rows by SHA-256 of `osint-pinboard-street-final-v2:` plus `osv5m_id`; take the first three camera positions at least 0.5 km from all old and newly accepted positions. Keep the first 20 eligible countries, for exactly **60 photos, three per country**. No substitutions for failed images. Original source and EXIF-free input hashes are fixed in the new manifest before inference.

## Frozen models and decision

- GeoCLIP 1.3.0, default global 100K-point gallery, first five unique locations, with no score calibration. This is the deployed baseline.
- PLONK_OSV_5M + StreetCLIP exact revisions, CPU, 32 seeded coordinate draws, 80 steps, 25-km density-ranked mode representatives as fixed in [development protocol](plonk-experiment-protocol.md). Multiple draws are **one model signal**, not independent corroboration.
- Run each once on the 60 new final photos. Both use the same files and camera coordinates. For each model report all-row top-1/top-5 at 1, 25, 200 km, top-1 >1,000 km, error/empty counts, median and p90 among returned predictions, and time per photo.
- A useful candidate-generation improvement requires PLONK top-1 within 25 km to beat GeoCLIP by at least **5/60**, top-5 within 25 km by at least **8/60**, and top-1 >1,000 km to be no worse. These thresholds do **not** authorize automatic confirmation. The original 70%/85% product gate still applies for that and is unlikely to pass.
- Even if the improvement threshold passes, PLONK stays an **explicitly enabled research/noncommercial option** because StreetCLIP weights carry CC BY-NC 4.0 terms. Do not bundle the weights, activate on existing cases automatically, or present sample density as a probability. Human source review remains mandatory.

This cohort remains European street-level public imagery. It does not measure general photos or establish absence from encoder pretraining. The prior `final` 60 is not reused for model selection.
