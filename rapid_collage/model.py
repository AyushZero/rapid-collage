from __future__ import annotations
import json
import os
import uuid
import math
from dataclasses import dataclass, asdict, field
from pathlib import Path

PHOTOS = {'.jpg', '.jpeg', '.png', '.webp', '.heic', '.heif', '.bmp', '.tif', '.tiff', '.avif'}
VIDEOS = {'.mp4', '.mov', '.mkv', '.avi', '.webm', '.m4v', '.mts', '.m2ts', '.mpeg', '.mpg'}

@dataclass
class Item:
    path: str
    kind: str
    id: str = field(default_factory=lambda: uuid.uuid4().hex)
    width: int = 0
    height: int = 0
    duration: float = 0
    rotation: int = 0
    x: float = 0
    y: float = 0
    zoom: float = 1
    mode: str = 'fill'
    trim_start: float = 0
    trim_end: float | None = None
    mute: bool = False
    reviewed: bool = False
    excluded: bool = False
    photo_duration: float | None = None
    frame_time: float | None = None
    error: str = ''

    @property
    def is_photo(self):
        return self.kind == 'photo' or self.frame_time is not None

    def length(self, default=0.2):
        if self.is_photo:
            return self.photo_duration or default
        return max(0, (self.trim_end if self.trim_end is not None else self.duration) - self.trim_start)

    def set_trim(self, start, end):
        end = min(self.duration, max(0, end))
        start = max(0, min(start, max(0, end - 0.001)))
        self.trim_start, self.trim_end = start, end

@dataclass
class Project:
    items: list[Item] = field(default_factory=list)
    width: int = 1080
    height: int = 1920
    fps: int = 30
    photo_duration: float = 0.2
    current: str = ''
    music: str = ''
    music_volume: float = 0.5
    video_volume: float = 1.0
    audio_fade: float = 0
    video_fade: float = 0

    def save(self, path):
        target = Path(path)
        target.parent.mkdir(parents=True, exist_ok=True)
        temp = target.with_suffix(target.suffix + '.tmp')
        with temp.open('w', encoding='utf-8') as stream:
            json.dump({'version': 1, **asdict(self)}, stream, ensure_ascii=False, indent=2)
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(temp, target)

    @classmethod
    def load(cls, path):
        data = json.loads(Path(path).read_text(encoding='utf-8'))
        if data.pop('version', 1) != 1:
            raise ValueError('Unsupported project version')
        data['items'] = [Item(**v) for v in data['items']]
        project = cls(**data)
        if not (2 <= project.width <= 16384 and 2 <= project.height <= 16384):
            raise ValueError('Invalid output dimensions')
        if project.width % 2 or project.height % 2:
            raise ValueError('Output dimensions must be even for H.264')
        if project.fps not in (24,25,30,60) or not .05 <= project.photo_duration <= 5:
            raise ValueError('Invalid montage timing settings')
        if len({i.id for i in project.items}) != len(project.items):
            raise ValueError('Duplicate media IDs')
        for item in project.items:
            if item.frame_time is not None and (item.kind != 'video' or not math.isfinite(item.frame_time) or item.frame_time < 0):
                raise ValueError('Invalid video frame selection')
            if item.kind not in ('photo','video') or item.mode not in ('fit','fill') or item.rotation % 90:
                raise ValueError('Invalid media transform')
            if not all(math.isfinite(v) for v in (item.x,item.y,item.zoom,item.trim_start,item.duration)):
                raise ValueError('Non-finite media settings')
            if not .1 <= item.zoom <= 8 or abs(item.x)>2 or abs(item.y)>2:
                raise ValueError('Media transform out of range')
            if item.trim_start<0 or (item.trim_end is not None and (not math.isfinite(item.trim_end) or item.trim_end<item.trim_start)):
                raise ValueError('Invalid trim range')
        return project

def discover(folder):
    paths = sorted(Path(folder).rglob('*'), key=lambda p: str(p).casefold())
    return [Item(str(p.resolve()), 'photo' if p.suffix.lower() in PHOTOS else 'video')
            for p in paths if p.is_file() and p.suffix.lower() in PHOTOS | VIDEOS]
