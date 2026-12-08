# FFmpeg tools

Place `ffmpeg.exe` and `ffprobe.exe` here, or put them on PATH. `FFMPEG` and `FFPROBE` environment variables can override detection. `imageio-ffmpeg` supplies an FFmpeg fallback but not FFprobe.

For this workspace, `ffprobe.exe` was extracted from [BtbN FFmpeg Builds](https://github.com/BtbN/FFmpeg-Builds), using `ffmpeg-master-latest-win64-gpl.zip` from the `latest` release. The distribution's GPL license is retained as `FFmpeg-LICENSE.txt`. Build recipes and upstream source references are in that repository. These third-party tools are separate from the application's Python source.

On another machine, obtain a complete build through [FFmpeg's Windows download links](https://ffmpeg.org/download.html) or `winget install --id Gyan.FFmpeg -e`.
