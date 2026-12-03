# Public-photo workflow rehearsal

2026-12-03. No user investigation photos were available, so this exercised the local workflow on public [OSM-Europe-1k photo `00297.jpg`](street-final-v3-manifest.json) (CC BY-SA 4.0), one member of the locked final_v3 evaluation. The input file was EXIF-free and its SHA-256 matched the pinned manifest. This is a **technical workflow check**, not an additional independent accuracy test or a user study.

1. Imported the image into a new case. Tesseract returned `ok: eng` and ten OCR characters.
2. Ran the optional pinned PLONK app worker. It saved five `unreviewed` location candidates. Its SHA-based seed and all five candidate coordinates matched the independently recorded [final_v3 evaluator row](plonk-final-v3-results.json) for the same bytes.
3. Ran the GeoCLIP app worker: five candidates, status `ok`. Ran Florence-2: status `ok`, two `unreviewed` visual clues (`scene`, `text`).
4. Exported the case ZIP and passed its integrity check. Created a full workspace backup, restored into a fresh directory with a new local token, and fetched the case through the authenticated API: HTTP 200, one photo, ten model location candidates and two visual clues. The packaged wheel included the browser assets and started an empty workspace.

For this photo, neither model located the camera within 25 km. The camera coordinate in the public metadata is 68.82026, 32.998906; PLONK's top-1 and closest of five are 1,144.82 km and 530.86 km away; GeoCLIP's are 315.24 km and 313.52 km away. The interface must therefore keep these as leads requiring independent review. This rehearsal did not contact Wikipedia, test map tile interactions, measure the UI with real users, or establish accuracy on user photos.
