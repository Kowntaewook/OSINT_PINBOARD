# Public-photo diagnostic: mixed scenes

2026-12-03. The twelve Commons photos and their camera coordinates were fixed in the [plan](public-photo-v2-plan.json), [manifest](public-photo-v2-manifest.json), and [protocol](public-photo-v2-protocol.md) before model inference. They are EXIF-free 960-pixel JPEGs with neutral filenames. The files cover three daytime streets, three night streets, three nature scenes, and three interiors. The explicit Commons `Location` template supplies the **camera** coordinate; titles and coordinates were not sent to either model. The photo bytes remain in local temporary storage.

Both models ran without errors on the same pinned inputs. GeoCLIP used its installed default 100K gallery and app candidate filter. PLONK used the unchanged app seed, 32 samples, 80 steps, cfg 0, and 25-km density ranking. [GeoCLIP rows](public-photo-v2-geoclip-results.json) and [PLONK rows](public-photo-v2-plonk-results.json) retain predictions, input and model hashes, distances, and versions.

| 25-km camera-distance hits | GeoCLIP | PLONK |
| --- | ---: | ---: |
| Top 1, all 12 | 5/12 | 2/12 |
| Top 5, all 12 | 5/12 | 3/12 |
| Top 1, daytime street (3) | 2 | 0 |
| Top 1, night street (3) | 1 | 1 |
| Top 1, nature (3) | 2 | 0 |
| Top 1, interior (3) | 0 | 1 |

GeoCLIP's top-1 median camera distance was 189.7 km; PLONK's was 198.6 km. Their top-5 medians were 146.7 and 60.7 km. GeoCLIP's two US street predictions landed within 1 km, while its Australian interior and Indian forest predictions missed by over 14,000 km. PLONK also missed those two scenes by thousands of kilometres. One PLONK interior prediction fell within 16 km, but the other two interiors were hundreds or thousands of kilometres away. These are individual cases, not an estimated scene accuracy rate.

The existing PLONK default is **not supported as a general accuracy winner** by this cohort. GeoCLIP wins here but lost the previously registered mostly European street benchmark; switching the default based on twelve manually chosen photos would tune to this sample. The 60-image product gate is still unmet. Neither model's score or PLONK sample density is a calibrated chance that a camera location is correct. Keep model outputs as unreviewed leads, prefer validated embedded GPS when present, and use readable place clues and source photos for human verification.

The accuracy review also found a separate EXIF defect: ExifTool returns raw positive latitude/longitude alongside a signed composite pair for south/west coordinates, and the import path had picked the raw values. The parser now uses the signed pair or applies explicit hemisphere refs; incomplete EXIF GPS without refs is withheld. A real ExifTool regression test covers both the south/west correction and the missing-ref case. This fixes a deterministic GPS error; it does not change the EXIF-free model scores above.

The cohort is a reproducible proxy for user uploads, not photos supplied by users. It is small, selected through Commons, may overlap either model's training material, and has source-coordinate uncertainty. A separately selected, larger set of ordinary photos and a predeclared model-selection rule are needed before changing the default or making a general accuracy claim.

## Local app workflow

The [workflow runner](../scripts/evaluate_public_photo_workflow.py) imports the first pinned image of each scene to one temporary case, waits for automatic PLONK analysis, runs Florence-2 and GeoCLIP through the service, and verifies the case ZIP CRC, photo count, and every exported photo SHA-256. [Workflow rows](public-photo-v2-workflow-results.json) retain OCR output, visual clues, run statuses, and location-candidate coordinates. All four photos had EXIF removed, so no GPS candidate was expected. The app stored five unreviewed candidates from each model per photo, and export reproduced all four original inputs byte-for-byte. All 40 saved candidate coordinates and ranks matched the independent model evaluators to within 1 metre.

Human inspection of the four image pixels found that Florence-2 read the daytime storefront name **BYRD COOKE COMPANY** where Tesseract produced mostly noise. The night photo's visible Chinese storefronts were not transcribed, and the nature photo produced a spurious `COURTESY.COM` text clue. The café interior produced many near-duplicate, incorrect menu strings. A manual query of the selected storefront text to the app's Photon/OSM source returned no place candidate. These examples demonstrate that OCR/visual text is a review aid, not reliable automatic geocoding.
