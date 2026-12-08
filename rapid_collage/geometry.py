"""One pixel-space transform used by Qt, Pillow and FFmpeg.

Positions are offsets in canvas units: x=.1 moves the image right by 10%
of the canvas width. Rotation is clockwise, before scaling and translation.
"""
from dataclasses import dataclass
import math

@dataclass(frozen=True)
class Placement:
    width: int
    height: int
    left: int
    top: int

def placement(width, height, canvas_w, canvas_h, rotation=0, zoom=1, x=0, y=0, mode='fill'):
    if min(width, height, canvas_w, canvas_h) <= 0:
        raise ValueError('Dimensions must be positive')
    if rotation % 90:
        raise ValueError('Rotation must be a multiple of 90')
    if not all(math.isfinite(v) for v in (zoom, x, y)) or zoom <= 0:
        raise ValueError('Invalid transform')
    if rotation % 180:
        width, height = height, width
    scale = (max if mode == 'fill' else min)(canvas_w / width, canvas_h / height) * zoom
    w, h = max(1, round(width * scale)), max(1, round(height * scale))
    return Placement(w, h, round((canvas_w-w)/2 + x*canvas_w), round((canvas_h-h)/2 + y*canvas_h))

def for_item(item, width, height, cw, ch):
    return placement(width, height, cw, ch, item.rotation, item.zoom, item.x, item.y, item.mode)

def ffmpeg_filter(item, cw, ch):
    p = for_item(item, item.width, item.height, cw, ch)
    rotate = {0: '', 90: 'transpose=clock,', 180: 'hflip,vflip,', 270: 'transpose=cclock,'}[item.rotation % 360]
    # Crop intersection first, then pad. This supports fill, fit and free panning.
    sx, sy = max(0, -p.left), max(0, -p.top)
    dx, dy = max(0, p.left), max(0, p.top)
    w, h = min(p.width-sx, cw-dx), min(p.height-sy, ch-dy)
    if w <= 0 or h <= 0:
        return f'{rotate}scale={cw}:{ch},drawbox=c=black:t=fill,setsar=1'
    return (f'{rotate}scale={p.width}:{p.height}:flags=lanczos,format=yuv444p,'
            f'crop={w}:{h}:{sx}:{sy},pad={cw}:{ch}:{dx}:{dy}:black,setsar=1')
