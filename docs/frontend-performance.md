# Frontend loading check

Historical measurement from 2026-12-03, before the higher-resolution texture change. Measured with a fresh headless Chrome context against the loopback FastAPI server. Figures below are **uncompressed response bytes** for the JS, CSS and globe texture used by the first GLOBE view. The local server does not apply gzip. HTML, favicon, API responses and investigator photos are outside this comparison.

| First-view asset | Before | After |
| --- | ---: | ---: |
| JavaScript | 2,606,929 B (one bundle) | 2,275,581 B (entry, globe, shared dependency) |
| CSS | 77,546 B | 46,700 B |
| Earth texture | 1,461,877 B (JPEG) | 663,160 B (WebP) |
| **Total** | **4,146,352 B** | **2,985,441 B** |

The first-view total fell by **1,160,911 B (28.0%)**. The former JPEG size is from the committed source asset; its JS and CSS sizes and the new first-view requests were checked in Chrome. Vite's output also lists each built chunk. The 3D globe remains on the default view, so its 1,955,582 B JS chunk still loads on first visit. This measurement does not establish faster paint or interaction on a low-end device.

The relationship graph now loads its 163,680 B JS and 15,869 B CSS only on NETWORK or OVERVIEW. The detailed map loads its 154,834 B JS and 15,607 B CSS only after **Load detailed map** is selected; no OpenStreetMap tile request occurred before that click in the browser check. After the click, the map loaded and requested two tiles. A simulated graph-chunk failure showed a reload action instead of a blank view. A 390px browser check found no horizontal overflow and moved the selected person record into view.

The current globe texture was replaced after this measurement with an 8192×4096 WebP (about 2.8 MB) derived from the NASA Blue Marble: Next Generation August image. The table above is a historical comparison, not a current first-view size claim. The source attribution is in [README](../README.md). Build hashes and exact byte counts can change with dependency versions; compare requests and assets from the same build when repeating this check.
