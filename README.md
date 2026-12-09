# Rapid Collage

## Start fresh

Use **New project** (or **Ctrl+N**) to start an empty workspace. New media belongs only to that new workspace. Adding files/folders appends to the current workspace; it does not implicitly reset it.

Before resetting, named work is saved to its existing project file. Unnamed work is saved as a uniquely named file under **`.state/projects/`**; the status bar shows its full path. Use Open to return to it. The app waits for that save to succeed; a save error leaves the current work open. Sources are never moved or deleted. Active exports/scans/removal operations must finish or be cancelled first.

A standalone offline Windows photo/video mosaic maker. Import selected files, a folder, or an existing Rapid Batch project and compose an irregular rectangular collage with simultaneous video tiles.

## Quick image adjustment

Click **Adjust images** to open a focused photo window, starting with the selected image. Drag directly over the image and release to crop immediately; no crop tool or Apply button is needed. Tiny clicks are ignored. Dragging again crops the remaining image further.

- **Anticlockwise / Clockwise** rotate 90 degrees, including an existing crop.
- Use the side arrows or **Left / Right** keys to move between photos. Videos are skipped; excluded photos remain available and are labeled.
- **Undo** or **Ctrl+Z** reverses the latest adjustment in this window, returning to its photo if necessary.
- **Done**, Escape or closing the window keeps your changes. Adjustments autosave and never modify source files.

Nearby photo previews are preloaded into a bounded three-image cache; loading failures appear in the window and do not block navigation. Crops apply after imported Rapid Batch source composition, before collage tile fit/fill. Returning to the main window leaves the collage marked **Changes pending**; click **Generate preview** when ready. Photos with crops also use those crops in image and MP4 exports.

## Compose

Adjust your settings first, then click **Generate preview** in the top toolbar. Imports, rotation, sizing, backgrounds and crop changes save immediately but do not repeatedly render the collage. **Changes pending** means the displayed preview is the previous composition. **Generating…** and an animated activity bar show when the background worker is running; completion shows **Preview ready**. Export image saves PNG/JPEG using the latest settings even if you have not refreshed the preview.

Select one or more tiles and use **Anticlockwise** / **Clockwise** for 90-degree turns. Rotation supports undo and saved projects and is applied after imported Rapid Batch crops. Click Generate preview to see the resulting layout.

**Fill canvas** is on for new projects. It builds an irregular partition covering the entire board, including the bottom edge, rather than packing fixed-size photos into rows with leftover spaces. Photos are reassigned to similarly shaped cells where possible; sizes vary slightly within your selected bounds. Edges are cropped to fill each cell without stretching, and crop positioning is constrained so it cannot expose background. Black bars already inside source images are not removed.

For an existing project, enable **Fill canvas · crop edges to fit**, then **Generate preview**. Older projects retain their saved composition until you change this setting. Disable Fill canvas when preserving every source edge is more important than filling the board. Exact filling, arbitrary source proportions and strict size bounds cannot always coexist without cropping; extreme ratios or tight bounds can require more than a small crop.

**Tile size range:** enable **Limit tile size variation**, then set **Smallest tile** and **Biggest tile**. These are percentages of the average included tile **area**, not width/height or a percentage of the whole canvas. Try **80% / 120%** for balanced sizes, or **100% / 100%** for equal areas. New projects start at **50% / 200%**. The current measured range appears below the controls. Larger/smaller adjustments still express your priorities, but stay inside the enabled bounds. Excluded items are not counted.

The layout first tries proportional mosaics within those bounds, then considers proportional row/column packings if needed. With Fill canvas off, tighter limits can leave more background gaps. With it on, size bounds apply to the fully filled board and may require more cropping. Images retain their proportions in both modes. Limits apply to normalized tile areas before final pixel rounding, so exported pixel areas can differ slightly. Settings support undo/redo, autosave and named projects. Existing older projects keep their stored layouts and load with limits off until you enable them. Disable the checkbox for the previous unrestricted layout behavior.

- Choose 9:16, 16:9, 1:1, 4:5, 3:2, A4 portrait/landscape, or custom pixel dimensions (2–8192). A4 presets are 2480×3508 and 3508×2480 pixels; no print-service integration is included.
- The bounded seeded layout search partitions horizontally and vertically, ranks canvas coverage, requested relative sizes and tiny-tile avoidance, and scales each source proportionally. In uncropped mode, portrait stays portrait and landscape stays landscape; unfillable area shows the background. Fill canvas instead optimizes photo placement and crops edges to fill every cell.
- Ctrl-click tiles or use extended selection in the bottom strip. Make selected larger/smaller changes relative area for the next generation. Excluded items remain in the strip. Drag the strip to reorder; Shuffle layout on next generation changes the seed.
- Choose a background color/image or transparent PNG. Background images deliberately fill the background. Transparency does not carry into JPEG or MP4.
- **Crop selected to fill tile** enables explicit per-tile crop/zoom; drag that tile to reposition. **Crop all to fill the canvas** enables Fill canvas for the next generation. Reset selected crop restores the tile's crop controls. Imported Rapid Batch decisions are retained as a source canvas, and any collage adjustment is applied on top.
- Ctrl+Z / Ctrl+Shift+Z undo/redo; Ctrl+S saves; X toggles exclusion outside typing controls. Save creates a named `.collage.json`; edits autosave it and `.state/recovery.collage.json`. The seed and chosen normalized tile rectangles are persisted for deterministic reopening. The sidebar scrolls independently on short windows.

## Simultaneous video

Select a video tile to set source in/out and **loop** or **hold** after its trimmed duration. All clips retain original speed. Photos remain visible for the whole composition.

- **shortest** ends at the shortest included trimmed video (10s + 5s becomes 5s).
- **longest** ends at the longest trimmed video; shorter clips loop by default (10s + 5s becomes 10s).
- **custom** uses the explicit seconds value. With only photos, this value supplies MP4 length.
- Audio is **silence** by default. Choose **music** plus a music file, or **clip** plus one included video's audio. A selected clip without audio is reported. Music loops to the composition length; selected clip audio follows its loop/hold choice, padding silence after a held clip ends.

**Play video preview** renders a low-resolution combined MP4 asynchronously, then plays it through Qt. A cache keyed by the complete project reuses unchanged previews; editing invalidates the key. It uses the same layout, crop and FFmpeg composition definitions as final output. **Edit layout** returns to the editable canvas. No unbounded set of live video decoders runs while editing.

## Export

Export image writes PNG/JPEG, using each video's trim-start frame. Export MP4 writes H.264 video, with AAC when an audio mode is enabled, at 24/25/30/60 FPS. MP4 dimensions must be even. Progress/cancel are visible during rendering; FFmpeg is terminated on cancellation, while a running Pillow operation may finish before cancellation is observed. Failed collage renders report an error rather than silently omitting a tile. Existing destinations, including sources, are refused.

To loop exactly the selected source range with bounded decoder memory, video tiles use temporary lossless FFV1 files on disk before the final H.264 composition. This can consume substantial temporary disk space, especially with many high-resolution videos. Proxy previews use smaller tiles. This version is CPU-encoded and is not optimized for hundreds of simultaneous high-resolution video tiles.

## Windows setup

1. Install 64-bit Python 3.11 or newer, with Python or the `py` launcher on PATH.
2. Run `setup.bat`. It creates this app's own `.venv` and installs `requirements.txt`.
3. Provide **both FFmpeg and FFprobe** on PATH or in `tools/`. `FFMPEG` and `FFPROBE` environment variables override detection. `imageio-ffmpeg` provides an FFmpeg fallback, but not FFprobe. See [tools/README.md](tools/README.md) for installation and third-party notices.
4. Run `launch.bat`. An optional project/catalog path can be passed to the launcher.

The application runs offline after installation. Initial package installation needs internet or predownloaded Windows-compatible wheels: `.venv\Scripts\python.exe -m pip install --no-index --find-links WHEEL_FOLDER -r requirements.txt`. No sibling app or parent virtual environment is required. Each repository has its own internal helpers; ordinary media files and documented project imports connect the tools.

## Tests and generated examples

Run `test.bat` or `.venv\Scripts\python.exe -m pytest -q`. Generate synthetic media using `.venv\Scripts\python.exe scripts/generate_samples.py`. Run `.venv\Scripts\python.exe scripts/validate_local.py` for desktop captures and measured 1,000-item workloads. Generated files go in ignored `sample-media/` and `sample-output/` directories. See [VALIDATION.md](VALIDATION.md) for actual results and limits.

Native multimedia UI tests run in fresh processes to avoid a Windows Qt backend lifetime crash between tests. Assertions are executed, not skipped. Dependencies, FFmpeg binaries, user media, saved projects/catalogs, recovery files and exports are deliberately not tracked.

## License

Application code is [MIT licensed](LICENSE). Third-party packages and external executables retain their own licenses; see [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md).
