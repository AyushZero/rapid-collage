from dataclasses import dataclass,field,asdict
from pathlib import Path
import json
import math
import os
import uuid
from .model import Item,Project
from .media import read_photo,probe
from .file_actions import selected_media

PRESETS={'9:16':(1080,1920),'16:9':(1920,1080),'1:1':(1080,1080),'4:5':(1080,1350),
         '3:2':(1620,1080),'A4 portrait':(2480,3508),'A4 landscape':(3508,2480)}

@dataclass
class Tile:
    item: Item
    weight: float=1
    crop: bool=False
    pan_x: float=0
    pan_y: float=0
    zoom: float=1
    source_canvas: list[int]|None=None
    end_mode: str='loop'
    rotation: int=0
    image_crop: list[float]|None=None

    @property
    def aspect(self):
        if self.source_canvas: w,h=self.source_canvas
        else:
            w,h=max(1,self.item.width),max(1,self.item.height)
            if self.item.rotation%180: w,h=h,w
        if self.rotation%180: w,h=h,w
        if self.image_crop:
            x,y,cw,ch=self.image_crop; w*=cw; h*=ch
        return w/h

    def rotate(self,degrees):
        for _ in range((degrees%360)//90):
            if self.image_crop:
                x,y,w,h=self.image_crop; self.image_crop=[max(0,1-y-h),x,h,w]
            self.rotation=(self.rotation+90)%360

    def crop_image(self,rect):
        x,y,w,h=self.image_crop or [0,0,1,1]
        rx,ry,rw,rh=rect
        self.image_crop=[x+rx*w,y+ry*h,rw*w,rh*h]

@dataclass
class CollageProject:
    tiles: list[Tile]=field(default_factory=list)
    width: int=1080
    height: int=1080
    seed: int=0
    layout: dict=field(default_factory=dict)
    background: str='#151b24'
    background_image: str=''
    transparent: bool=False
    duration_mode: str='shortest'
    custom_duration: float=5
    fps: int=30
    audio_mode: str='silence'
    audio_source: str=''
    music: str=''
    fill_canvas: bool=True
    limit_tile_sizes: bool=True
    min_tile_percent: float=50
    max_tile_percent: float=200

    def included(self): return [t for t in self.tiles if not t.item.excluded]

    def duration(self):
        lengths=[t.item.length() for t in self.included() if not t.item.is_photo]
        if not lengths or self.duration_mode=='custom': return self.custom_duration
        return (min if self.duration_mode=='shortest' else max)(lengths)

    def save(self,path):
        path=Path(path); path.parent.mkdir(parents=True,exist_ok=True)
        temp=path.with_suffix(path.suffix+'.tmp')
        with temp.open('w',encoding='utf-8') as f:
            json.dump({'type':'rapid-collage','version':1,**asdict(self)},f,ensure_ascii=False,indent=2)
            f.flush(); os.fsync(f.fileno())
        os.replace(temp,path)

    @classmethod
    def load(cls,path):
        data=json.loads(Path(path).read_text(encoding='utf-8'))
        if data.pop('type',None)!='rapid-collage' or data.pop('version',None)!=1: raise ValueError('Unsupported collage project')
        # Existing saved compositions retain their original behavior until limits are enabled.
        data.setdefault('limit_tile_sizes',False)
        data.setdefault('fill_canvas',False)
        data['tiles']=[Tile(item=Item(**v.pop('item')),**v) for v in data['tiles']]
        p=cls(**data)
        if any(not isinstance(v,int) or not 2<=v<=8192 for v in (p.width,p.height)): raise ValueError('Canvas dimensions must be 2–8192')
        if p.fps not in (24,25,30,60) or not 0<p.custom_duration<=86400: raise ValueError('Invalid output timing')
        if p.duration_mode not in ('shortest','longest','custom') or p.audio_mode not in ('silence','music','clip'): raise ValueError('Invalid mode')
        if len({t.item.id for t in p.tiles})!=len(p.tiles): raise ValueError('Duplicate media IDs')
        if not isinstance(p.limit_tile_sizes,bool) or not (math.isfinite(p.min_tile_percent) and math.isfinite(p.max_tile_percent) and 10<=p.min_tile_percent<=100<=p.max_tile_percent<=1000):
            raise ValueError('Tile size limits must contain the average: minimum 10–100%, maximum 100–1000%')
        for t in p.tiles:
            if t.image_crop is not None:
                r=t.image_crop
                if len(r)!=4 or not all(math.isfinite(v) for v in r) or min(r[:2])<0 or min(r[2:])<=0 or r[0]+r[2]>1+1e-9 or r[1]+r[3]>1+1e-9 or not t.item.is_photo:
                    raise ValueError('Invalid image crop')
            if t.rotation not in (0,90,180,270): raise ValueError('Invalid tile rotation')
            if not all(math.isfinite(v) for v in (t.weight,t.pan_x,t.pan_y,t.zoom)) or not .1<=t.weight<=10 or not 1<=t.zoom<=8 or t.end_mode not in ('loop','hold'):
                raise ValueError('Invalid tile settings')
        return p

def import_media(paths,existing=()):
    items=selected_media(paths,[t.item for t in existing])
    for item in items:
        if item.kind=='photo':
            try: _,(item.width,item.height)=read_photo(item.path,1)
            except Exception as exc: item.error=str(exc)
    return [Tile(item) for item in items]

def import_rapid(path):
    source=Project.load(path)
    tiles=[]
    for item in source.items:
        if item.excluded: continue
        item.id=uuid.uuid4().hex
        tiles.append(Tile(item,source_canvas=[source.width,source.height]))
    return tiles
