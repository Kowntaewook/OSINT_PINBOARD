# Street image model improvement, measured on a new locked cohort

2026-12-03. The old 120-photo evaluation found that GeoCLIP's fixed 100K-coordinate gallery cannot even contain a point within 25 km of every camera: 32/60 development and 39/60 old final images have one. A [fixed Europe grid experiment](geoclip-grid-experiment.md) eliminated that coverage ceiling but barely changed development ranking: top-1 25 km **1/60**, top-5 **3/60**. [Raw grid result](geoclip-grid-development-results.json). The main remaining problem is ranking and scene generalization, not only coordinate density.

The [PLONK development protocol](plonk-experiment-protocol.md) fixed model/encoder revisions, 32 seeded samples, 80 steps and density-based top-five ranking before batch inference. [Development raw result](plonk-development-results.json): top-1 **10/60**, top-5 **16/60** within 25 km; median distances 136.776 and 49.576 km, respectively. Samples are not independent votes or probabilities.

The [new final protocol](plonk-final-v2-protocol.md) then fixed 60 previously unused photos (20 country codes × 3 images), hashes, models and the improvement gate before either model ran. Both used the [same pinned inputs](street-final-v2-manifest.json) exactly once. Raw outputs: [GeoCLIP](geoclip-final-v2-results.json), [PLONK](plonk-final-v2-results.json).

**Application alignment note:** Independent code review found that this historical PLONK evaluation seeded samples by numeric dataset image ID; the application seeds by imported image SHA-256. The reported final_v2 scores measure the historical protocol, not the exact app candidate set. The [new final_v3 protocol](plonk-final-v3-protocol.md) fixed a fresh image cohort and a shared app/evaluator seed rule before another comparison.

| Final v2 metric, all 60 photos | GeoCLIP 1.3.0 | PLONK_OSV_5M |
| --- | ---: | ---: |
| Top-1 within 25 km | 4/60 (6.67%) | **11/60 (18.33%)** |
| Closest of top 5 within 25 km | 5/60 (8.33%) | **15/60 (25.00%)** |
| Top-1 over 1,000 km | 12/60 (20.00%) | **5/60 (8.33%)** |
| Top-1 median distance among returned predictions | 418.028 km | **103.325 km** |
| Top-5 median distance among returned predictions | 210.944 km | **41.398 km** |
| Empty/error | 0/60 | 0/60 |

PLONK beats the preregistered *candidate-generation improvement* thresholds (≥5 and ≥8 extra 25-km hits, no more very large errors): differences are +7, +10 and −7, respectively. It **does not** pass the original product gate of 70% top-1 and 85% top-5 within 25 km. Both models still frequently miss an entire city or country. The result supports an optional, explicitly unverified PLONK lead, not automatic geolocation.

The PLONK head's model card is MIT, but its actual OSV inference path loads [StreetCLIP weights licensed CC BY-NC 4.0](https://huggingface.co/geolocal/StreetCLIP). The app does not bundle or automatically download them; any optional local PLONK use must honor those terms. Its model and encoder weight SHA-256 values and exact cached revisions are in the raw results. This test covers public, mostly European street images only; it cannot establish performance on normal social photos, night scenes, indoors or elsewhere. Encoder training overlap is unknown.

## Application-aligned independent final_v3

The app and evaluator now call the same SHA-256 seed function. On the old 60-image development split, the aligned PLONK rule gave top-1 **9/60**, top-5 **17/60** within 25 km, and **10/60** top-1 errors over 1,000 km. [Raw aligned development output](plonk-development-app-seed-results.json). The old GeoCLIP development result was **0/60**, **2/60**, and **24/60**, respectively; this development comparison was diagnostic only.

The [committed final_v3 plan and input hashes](street-final-v3-manifest.json) select 60 new source images across 20 countries, disjoint from all previous 180 images. The plan and [registered evaluation protocol](plonk-final-v3-protocol.md) were committed before either model ran. Both final_v3 models used the same files. Raw outputs: [GeoCLIP](geoclip-final-v3-results.json), [PLONK](plonk-final-v3-results.json).

| Final_v3 metric, all 60 photos | GeoCLIP 1.3.0 | PLONK_OSV_5M, app seed |
| --- | ---: | ---: |
| Top-1 within 25 km | 1/60 (1.67%) | **11/60 (18.33%)** |
| Closest of top 5 within 25 km | 3/60 (5.00%) | **21/60 (35.00%)** |
| Top-1 over 1,000 km | 10/60 (16.67%) | **5/60 (8.33%)** |
| Top-1 median distance | 478.893 km | **65.203 km** |
| Top-5 median distance | 238.244 km | **33.139 km** |
| Empty/error | 0/60 | 0/60 |

The registered candidate-improvement rule passes: +10 top-1 hits, +18 top-5 hits, and 5 fewer errors over 1,000 km. The original automatic-location product gate still **fails**: 18.33%/35.00% is far below 70%/85%. This supports only an optional, unreviewed research candidate. The comparison does not evaluate user-selected photos, non-European areas, or the full interactive workflow, and StreetCLIP training overlap remains unknown.
