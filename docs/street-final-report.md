# Locked street photo evaluation result

2026-12-03. After the [selection and acceptance rules](street-benchmark-protocol.md), input hashes, [development results](street-development-results.json), and [product decision](street-model-decision.md) were committed, GeoCLIP 1.3.0 ran once on the untouched 60-image final split. The [raw predictions](street-final-results.json) include every candidate, per-image distance, model version and timing. All 60 inputs passed hash and EXIF checks. No evaluation runtime errors occurred.

| Measure (all 60 final photos) | Result | Gate | Pass? |
| --- | ---: | ---: | --- |
| Top-1 within 25 km | 0/60 (0%) | ≥70% | No |
| Closest of top 5 within 25 km | 2/60 (3.33%) | ≥85% | No |
| Top-1 over 1,000 km | 20/60 (33.33%) | ≤5% | No |
| Empty or error | 0/60 (0%) | ≤2% | Yes |

The gate **fails**. Top-1 median distance is 548.689 km and the closest of five median is 305.307 km, both among the 60 returned predictions. The development split was similarly weak (0/60 and 2/60 within 25 km). Output availability is not location accuracy.

The product therefore keeps GeoCLIP as unverified leads and requires source-based human review. It must not describe these coordinates as a confirmed camera location or display scores as location probabilities. This test covers street-level public photos across 27 country codes, heavily weighted toward Europe. It does not measure interiors, nature, night images, other regions or deployment-specific photo collections. Possible model pretraining overlap with the public dataset is unknown.

To reproduce from the pinned source, run `scripts/prepare_street_benchmark.py pin` with the exact metadata revision and then `scripts/evaluate_geoclip.py` with `--manifest docs/street-evaluation-manifest.json --split final --image-dir /tmp/osint-street-evaluation`. This will re-run the model; the recorded final result above is the one-time decision result.
