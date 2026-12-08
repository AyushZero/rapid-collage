# Validation — 8 December 2026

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
