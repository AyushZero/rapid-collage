# Validation — 8 December 2026

## Tile-size range follow-up

Added persisted minimum/maximum tile areas relative to the included-tile average, with new-project defaults of 50%–200% and explicit opt-in for legacy saved projects. Candidate layouts outside the configured bounds are rejected; proportional bounded-area packings provide a non-cropping fallback. Exports requested while a changed layout is still computing regenerate its rectangles instead of using the prior layout.

Tests cover one/two/many sources, mixed and extreme aspect ratios, narrow canvases, equal-area bounds, deterministic generation, non-overlap, preserved aspect ratios, weighted enlargement with an upper cap, exclusion, project round trips, legacy layout preservation, invalid limits, UI regeneration, undo/redo and persistence. The full suite passes **23 tests**. A generated mixed photo/video collage at 80%–120% was visually inspected; all seven tiles had equal normalized area, with 70.7% canvas coverage. Remaining space stays background rather than becoming an implicit crop. Native video/render regressions remain in the suite. Final pixel rounding may slightly change measured pixel areas.

## New-workspace follow-up — 8 December 2026

Full regression suite after this change: **16 passed**.

Added prominent New project / New scan / New catalog controls and Ctrl+N. Unnamed JSON workspaces are checkpointed under `.state/projects/` before resetting; named projects retain their existing file. The reset waits for successful persistence. Classifier commits pending tags to the old SQLite catalog, then clears the active filters and preview for the new catalog. Source media stays unchanged.

Regression tests cover preserving old content, clearing the current workspace, blank recovery state, importing fresh media without mixing old items, and classifier tag/filter isolation. Rapid Batch additionally verifies that a failed checkpoint leaves the current project intact. Collage's import callbacks are isolated by project generation, and its controls fit a 1366×640 window with the new action visible.

## Functional and compatibility checks

15 tests passed. Coverage includes selected/Rapid-project import, persistence, deterministic non-overlapping proportional layouts, mixed orientations, relative enlargement, exclusion, background gaps and alpha output, undo and short-window layout. Actual FFmpeg exports verify 10s/5s shortest=5s and longest=10s, trimmed-range looping, custom duration, hold behavior, silence/selected-clip/music audio, cancellation and source collision rejection. A rotation/zoom/pan test compares the still preview render against a decoded final MP4 frame. The combined preview is rendered and played through native Qt in a fresh process. A separate cache test verifies unchanged-preview reuse and edit invalidation.

Generated demo: five different photo aspect ratios plus 5-second and 10-second synthetic videos. Normal/short captures show an irregular mosaic retaining full source content and the bottom thumbnail strip.

## Independent installation check

The entire app source, scripts, tests and locally supplied FFprobe were copied to a temporary directory with **no sibling application folders**. `.state`, generated media, caches and Git metadata were omitted. The suite ran there with this repository's own `.venv` interpreter, no `PYTHONPATH`, and user site packages disabled. Assertions verified the package resolved from the temporary source and `sys.prefix` was the app's own environment. The parent workspace environment was not used.

Final isolated run: **15 passed in 12.75s**. Native Qt tests run individually in fresh processes rather than suppressing native-backend failures. `test.bat` uses the same local interpreter.

## Desktop inspection

The application launched on Windows with PySide6 6.12.1 / Python 3.11.9. Desktop captures were generated at normal 1450×850 and short 1366×640 logical window sizes (display scaling may enlarge PNG dimensions). The short-window checks passed and controls remained accessible. Captures are locally reproducible using `scripts/validate_local.py` and are intentionally excluded from Git.

## Measured synthetic workload

These are single-run wall-clock measurements on this development machine, using generated files. They are **not** a performance guarantee for personal HEIC/4K media or 1,000 simultaneous videos. Timing excludes fixture generation. Graph/matching measurements use metadata; import measurements read tiny generated JPEGs. Full-resolution preview memory was not benchmarked with 1,000 large real files.

```json
{
  "application": "rapid-collage",
  "items": 1000,
  "synthetic": true,
  "import_seconds": 1.5926938000002338,
  "layout_seconds": 0.07463909999978569,
  "short_window_actual_size": [
    1366,
    640
  ],
  "filmstrip_bottom": 607
}
```

## Limits and reproducibility

- Run `test.bat` for functional tests. Run `scripts/generate_samples.py` then `scripts/validate_local.py` through the local `.venv` for sample projects, UI captures and timing JSON.
- Native codec/device behavior varies by Windows installation. Validation used generated H.264/AAC media, not a complete corpus of camera codecs. Physical sound-device listening, every HEIC flavor, HDR/color-managed workflows, and GPU encoding were not exhaustively tested.
- UI screenshots and functional assertions are separate from the 1,000-item model/import measurements. No sustained real-media editing latency benchmark is claimed.
- Offline runtime is implemented; clean installation requires dependencies and FFmpeg/FFprobe available locally or an initial download. No packaged executable installer is provided.
- No user media, catalogs, saved projects, recovery files, binaries, virtual environments or generated exports are included in the public repository.


## 9 December 2026 — manual generation and rotation

- Full suite: **30 passed**. Native UI tests run in fresh processes.
- Generated asymmetric images verify 90/180/270-degree rotations, both plain and on top of imported source canvases; proportions and rendered pixels agree.
- UI regression checks imports/settings do not render automatically, both rotation buttons, pending state, visible busy feedback, one render per click, undo and persisted rotation.
- Existing video export/playback, layout bounds, persistence and short-window tests pass.
- Inspected a generated 1366x640 desktop capture: main Generate preview action, ready status and bottom filmstrip remain visible. Rotation buttons were placed at the top of the sidebar for short windows.
- Indicator is indeterminate during image generation; it does not claim a measurable percentage or ETA. Real personal media collections were not used in this check.


## 9 December 2026 — quick image adjustment

- Full suite: **34 passed** with generated media; native UI cases run in fresh processes.
- Real mouse drags verify immediate normalized cropping without an Apply action, click rejection, clockwise/anticlockwise rotation, undo across images, arrow-key navigation, autosave and project reload.
- Pixel tests verify repeated cropping, crop-then-rotate in both directions, resulting aspect ratios, and preservation of imported Rapid Batch source canvases.
- Missing-source UI test verifies an inline error and continued navigation to the next image.
- Inspected the adjustment window at 1000x640 logical pixels: large central image, side arrows, Undo above the two rotation buttons, all controls visible. Preview cache is bounded to three images with one decoding worker and no more than three pending loads.
- Photo adjustments use the shared still-rendering path for PNG/JPEG and photo tiles in MP4; actual personal collections and every source codec were not tested.


## 9 December 2026 — filled irregular mosaics

- Full suite: **40 passed**. New fill-mode coverage tests include 1, 7, 307 and 1,000 mixed-orientation tiles, odd canvas dimensions, determinism and 80–120% tile-area limits.
- Raster coverage masks contain no uncovered pixels. Actual Pillow composition test with extreme pan offsets contains only source color, with no background seams. Fill mode clamps placement to prevent exposed edges.
- A 307-item synthetic metadata layout took **0.13 seconds** locally; this measures layout only, excluding source decoding/rendering. Inspected its colored, numbered rectangle visualization for irregularity and complete coverage.
- Fill mode searches seeded full-canvas partitions and reassigns equally weighted sources by aspect ratio to reduce cropping. Existing video/export tests passed using the new default; ordinary and imported-photo crop tests remain covered.
- Existing projects without the new field load in the prior uncropped mode. A UI test verifies explicitly enabling Fill canvas, deferred generation, full coverage and persistence.
- Cropping is necessary for exact filling with arbitrary source ratios and strict area bounds. The amount depends on the collection; source-internal black bars and transparent source pixels are not removed.
