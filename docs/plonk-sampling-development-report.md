# PLONK sampling experiments: no configuration change

2026-12-03. The [registered development protocol](plonk-sampling-development-protocol.md) fixed two sequential, single-variable experiments after final_v3. Both used the same 60 development photos, pinned input hashes, SHA-based per-photo seeds, PLONK/StreetCLIP revisions, 80 steps, CPU, and 25-km density ranking as the app. [Guidance raw output](plonk-development-cfg2-results.json); [128-sample raw output](plonk-development-128-results.json). Historical [32-sample app-seed baseline](plonk-development-app-seed-results.json). All 60 photos returned candidates without an error in each run.

| Development metric | Baseline: 32, cfg 0 | Guidance: 32, cfg 2 | More draws: 128, cfg 0 |
| --- | ---: | ---: | ---: |
| Top-1 within 25 km | 9/60 | 10/60 | 9/60 |
| Closest of top 5 within 25 km | 17/60 | 10/60 | 17/60 |
| Any raw sample within 25 km | 26/60 | 11/60 | 35/60 |
| Top-1 over 1,000 km | 10/60 | 8/60 | 10/60 |
| Warm per-photo median inference time | 1.17 s | 1.42 s | 1.93 s |

The paper's guidance scale 2 did not improve this application's five-candidate task; it concentrated samples and lost raw 25-km coverage. Increasing the sample count improved raw coverage by 9 photos but did not improve the five displayed candidates. Both configurations fail their registered adoption rules, so **the application remains at 32 samples and cfg 0**. No new final holdout was opened because neither development configuration qualified. These times exclude starting the worker and loading/hashing model weights, so they are not click-to-result latency.

For the 128-sample run, even an oracle selecting five samples with knowledge of the camera coordinate could reach at most 35/60 within 25 km because the remaining 25 photos have no nearby draw. This ceiling is diagnostic, not a deployable selection method. More draws or reordering alone do not establish the original 70% top-1 / 85% top-5 product gate. The development images are European streets, and the model's performance on ordinary user photos is still unmeasured.
