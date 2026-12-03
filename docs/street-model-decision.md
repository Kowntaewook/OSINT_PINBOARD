# Street photo model decision (frozen before final split)

2026-12-03. The 60-image development split was run once using the installed GeoCLIP 1.3.0 weights and the pinned EXIF-free JPEG inputs. [Raw predictions and per-image distances](street-development-results.json) are retained.

| Metric, all 60 photos | Development result | Preregistered product gate |
| --- | ---: | ---: |
| Top-1 within 25 km | 0/60 (0%) | ≥70% |
| Closest of top 5 within 25 km | 2/60 (3.33%) | ≥85% |
| Top-1 more than 1,000 km away | 24/60 (40%) | ≤5% |
| Empty or error | 0/60 (0%) | ≤2% |

The gate fails decisively. GeoCLIP's raw score is **not a calibrated probability**. A simple score cutoff does not rescue this cohort: for scores ≥0.04, 25/60 predictions remain, none is within 25 km and 6 are over 1,000 km away. This cutoff was inspected only on development data and is **not** deployed.

## Frozen product behavior

- Continue to offer GeoCLIP coordinates as *unverified alternatives*, never as an automatically confirmed camera site. Keep human review required. No automatic score-to-confidence translation or score-based strong claim is added.
- Record each prediction batch, model version, rank and input photo hash. A newer batch supersedes older model alternatives in location comparison; old rows remain in the case for audit. An empty or failed latest run does not silently reuse old model coordinates.
- EXIF camera GPS, model alternatives, Wikipedia article points and directional shadow checks remain distinct evidence types. A model/Wikipedia spatial match alone is not proof that the camera was there.
- The final split will be run once with this code and evaluated against the preregistered gate. We are not tuning on final results.

This is a useful safety and provenance improvement, **not** an accuracy breakthrough. A better street-photo model would require a separate, same-input evaluation and compatible usage terms before adoption. The public dataset may overlap pretrained data; even a passing result could not establish unseen-photo performance.
