from __future__ import annotations
import json
import os
import shutil
import subprocess
import threading
import time
from pathlib import Path
from PIL import Image, ImageOps
from .geometry import for_item

try:
    from pillow_heif import register_heif_opener
    register_heif_opener()
except ImportError:
    pass

CREATE_FLAGS = subprocess.CREATE_NO_WINDOW if os.name == 'nt' else 0

def binary(name):
    override = os.environ.get(name.upper())
    local = Path(__file__).resolve().parent.parent / 'tools' / (name + ('.exe' if os.name == 'nt' else ''))
    found = override or (str(local) if local.exists() else shutil.which(name))
    if found:
        return found
    if name == 'ffmpeg':
        try:
            import imageio_ffmpeg
            return imageio_ffmpeg.get_ffmpeg_exe()
        except ImportError:
            pass
    raise RuntimeError(f'{name} not found. Install FFmpeg and FFprobe; see README.')

def run(args, timeout=60):
    result = subprocess.run(args, capture_output=True, creationflags=CREATE_FLAGS, timeout=timeout)
    if result.returncode:
        raise RuntimeError(result.stderr.decode('utf-8', errors='replace')[-2500:])
    return result.stdout

def probe(path):
    data = json.loads(run([binary('ffprobe'), '-v', 'error', '-show_streams', '-show_format', '-of', 'json', path]))
    stream = next(s for s in data['streams'] if s['codec_type'] == 'video')
    rotation = float(stream.get('tags', {}).get('rotate', 0))
    for side in stream.get('side_data_list', []):
        rotation = float(side.get('rotation', rotation))
    w, h = int(stream['width']), int(stream['height'])
    if round(rotation) % 180:
        w, h = h, w
    duration = float(stream.get('duration') or data.get('format', {}).get('duration') or 0)
    return w, h, duration, any(s['codec_type'] == 'audio' for s in data['streams'])

def read_photo(path, limit=None):
    with Image.open(path) as original:
        # EXIF transpose must happen before the preview dimensions are recorded.
        size = original.size
        if original.getexif().get(274,1) in (5,6,7,8):
            size = (size[1],size[0])
        if limit:
            # JPEG decoders can downsample without allocating the full camera image.
            original.draft('RGB',(limit,limit))
        image = ImageOps.exif_transpose(original)
        if limit:
            image.thumbnail((limit, limit), Image.Resampling.LANCZOS)
        if image.mode in ('RGBA', 'LA') or 'transparency' in image.info:
            rgba = image.convert('RGBA')
            image = Image.new('RGB', rgba.size, 'black')
            image.paste(rgba, mask=rgba.getchannel('A'))
        else:
            image = image.convert('RGB')
        return image.copy(), size

def render_photo(item, cw, ch):
    if item.frame_time is not None:
        image = video_frame(item.path, item.frame_time, limit=None)
        size = image.size
    else:
        image, size = read_photo(item.path)
    p = for_item(item, *size, cw, ch)
    if item.rotation % 360:
        image = image.rotate(-item.rotation, expand=True)
    image = image.resize((p.width, p.height), Image.Resampling.LANCZOS)
    result = Image.new('RGB', (cw, ch), 'black')
    result.paste(image, (p.left, p.top))
    return result

def video_frame(path, timestamp=0, limit=1280, cancel=None):
    import io
    args = [binary('ffmpeg'), '-v', 'error', '-ss', str(max(0, timestamp)), '-i', path,
            '-frames:v', '1']
    if limit:
        args += ['-vf', f'scale={limit}:{limit}:force_original_aspect_ratio=decrease']
    args += ['-f', 'image2pipe', '-vcodec', 'png', '-threads', '1', '-']
    process = subprocess.Popen(args, stdout=subprocess.PIPE, stderr=subprocess.PIPE, creationflags=CREATE_FLAGS)
    deadline = time.monotonic() + 30
    while True:
        try:
            out, err = process.communicate(timeout=0.1)
            break
        except subprocess.TimeoutExpired:
            if (cancel is not None and cancel.is_set()) or time.monotonic() > deadline:
                process.kill()
                process.communicate()
                raise RuntimeError('Preview cancelled or decoder timed out')
    if process.returncode or not out:
        raise RuntimeError(err.decode(errors='replace')[-1000:] or 'No video frame')
    return Image.open(io.BytesIO(out)).convert('RGB')
