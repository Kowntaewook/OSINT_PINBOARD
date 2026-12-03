# Fixed Europe grid experiment (development only)

Registered 2026-12-03 before any dense-grid GeoCLIP inference.

The installed GeoCLIP 1.3.0 has a fixed 100,000-point GPS gallery. For the pinned 120-photo street cohort, an oracle selecting the nearest gallery point could be within 25 km on only 32/60 development and 39/60 old final photos. The current 70%/85% 25-km gates are impossible with that gallery. This diagnoses a coverage ceiling; it does not explain all model ranking errors.

Experiment: replace the gallery with a declared **Europe region prior**: latitude 34° through 72° inclusive and longitude −25° through 45° inclusive, in 0.25° increments (42,993 coordinates). Keep GeoCLIP 1.3.0 weights, EXIF-free JPEGs, top-five unique-coordinate rule, and all 60 original development inputs unchanged. Compare the same 1/25/200-km and >1,000-km metrics. A Europe-only grid must only be used when a human has already narrowed the region; it is not a worldwide inference strategy. Changing gallery size changes softmax scores, so score values cannot be compared with default-gallery scores as confidence.

If development results improve materially, freeze the product behavior and evaluate on a **new** untouched, geographically balanced final cohort selected from remaining OSV-Europe-1k images. The previous 60-photo final results are already visible and cannot be used for model selection.
