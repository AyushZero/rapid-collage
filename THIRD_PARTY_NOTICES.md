# Third-party notices

The MIT license applies to application code, not third-party dependencies.

- PySide6 / Qt: the installed distribution carries its LGPL/GPL/commercial terms and notices. This project uses dynamically installed Python packages; retain their notices in redistributed packages.
- Pillow, pillow-heif, imageio-ffmpeg, pytest, and their transitive dependencies retain their upstream licenses. Beat Sync additionally uses NumPy and SciPy; Rapid Batch uses Send2Trash. Exact dependencies are listed in `requirements.txt`.
- FFmpeg/FFprobe licensing depends on the selected build. No executables are committed. `tools/FFmpeg-LICENSE.txt` retains the license supplied with the locally tested BtbN GPL build. See `tools/README.md` for its build/source provenance. Bundling a different FFmpeg build requires retaining that build's own license and corresponding notices.
- Internal helper provenance is recorded in `PROVENANCE.md` where applicable. Generated example shapes, colors and tones contain no user media.
