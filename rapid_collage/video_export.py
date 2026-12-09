"""Disk-backed trimmed loops keep decoder memory bounded and preview/export identical."""
import copy
import os
import tempfile
from pathlib import Path
from .export import Exporter
from .media import probe
from .geometry import ffmpeg_filter
from .model import Item
from .layout import pixel_rect,generate
from .render import background,tile_image

class CollageExporter(Exporter):
    def render_video(self,target,width=None,height=None):
        p=copy.deepcopy(self.project); p.width=width or p.width; p.height=height or p.height
        target=Path(target).resolve()
        if target.exists(): raise ValueError('Choose a new destination; existing files are not overwritten')
        if p.width%2 or p.height%2: raise ValueError('MP4 requires even canvas dimensions')
        tiles=p.included()
        if not tiles: raise ValueError('No included tiles')
        if not p.layout: p.layout=generate(p)
        duration=round(p.duration()*p.fps)/p.fps
        if duration<=0: raise ValueError('Trimmed duration must contain at least one output frame')
        target.parent.mkdir(parents=True,exist_ok=True)
        with tempfile.TemporaryDirectory(prefix='collage-',dir=target.parent) as work:
            root=Path(work); bg=root/'background.png'; background(p,p.width,p.height,transparent=False).convert('RGB').save(bg)
            args=['-loop','1','-framerate',str(p.fps),'-i',str(bg)]
            filters=['[0:v]format=rgba[base0]']; overlays=[]
            for n,tile in enumerate(tiles,1):
                self.check(); item=tile.item
                x,y,w,h=pixel_rect(p.layout[item.id],p.width,p.height)
                if item.is_photo:
                    source=root/f'{n}.png'; tile_image(tile,w,h,fill_canvas=p.fill_canvas).save(source)
                    args+=['-loop','1','-framerate',str(p.fps),'-i',str(source)]
                    filters.append(f'[{n}:v]format=rgba,setsar=1[v{n}]')
                else:
                    item.width,item.height,item.duration,_=probe(item.path)
                    length=item.length()
                    if length<=0: raise ValueError(f'Empty video trim: {item.path}')
                    source=root/f'{n}.mkv'
                    prefix=''
                    if tile.source_canvas:
                        prefix=ffmpeg_filter(item,*tile.source_canvas)+','
                        sw,sh=tile.source_canvas; rotation=0
                    else: sw,sh,rotation=item.width,item.height,item.rotation
                    transform=Item(item.path,'video',width=sw,height=sh,rotation=(rotation+tile.rotation)%360,mode='fill' if tile.crop or p.fill_canvas else 'fit',
                                   x=tile.pan_x,y=tile.pan_y,zoom=tile.zoom)
                    if p.fill_canvas:
                        from .geometry import for_item
                        placement=for_item(transform,sw,sh,w,h)
                        transform.x=max(-(placement.width-w)/2/w,min((placement.width-w)/2/w,transform.x))
                        transform.y=max(-(placement.height-h)/2/h,min((placement.height-h)/2/h,transform.y))
                    final_filter=ffmpeg_filter(transform,w,h).replace('format=yuv444p','format=rgba').replace(':black',':black@0')
                    frames=max(1,round(min(length,duration)*p.fps))
                    self.command(['-ss',str(item.trim_start),'-i',item.path,'-an','-vf',prefix+final_filter+f',fps={p.fps}',
                                  '-frames:v',str(frames),'-c:v','ffv1','-pix_fmt','bgra',str(source)])
                    if tile.end_mode=='loop': args+=['-stream_loop','-1']
                    args+=['-i',str(source)]
                    filters.append(f'[{n}:v]setpts=PTS-STARTPTS,tpad=stop_mode=clone:stop_duration={duration},format=rgba[v{n}]')
                filters.append(f'[base{n-1}][v{n}]overlay={x}:{y}:eof_action=repeat:format=auto[base{n}]')
                self.notify(n,len(tiles)+1,Path(item.path).name)
            audio_index=len(tiles)+1
            if p.audio_mode=='music':
                if not p.music: raise ValueError('Choose background music')
                args+=['-stream_loop','-1','-i',p.music]
            elif p.audio_mode=='clip':
                tile=next((t for t in tiles if t.item.id==p.audio_source and not t.item.is_photo),None)
                if tile is None: raise ValueError('Choose an included video for audio')
                item=tile.item
                if not probe(item.path)[3]: raise ValueError('The selected video has no audio')
                soundtrack=root/'clip-audio.wav'
                self.command(['-ss',str(item.trim_start),'-i',item.path,'-t',str(item.length()),'-vn','-c:a','pcm_s16le',str(soundtrack)])
                if tile.end_mode=='loop': args+=['-stream_loop','-1']
                args+=['-i',str(soundtrack)]
            filters.append(f'[base{len(tiles)}]format=yuv420p[out]')
            args+=['-filter_complex_threads','1','-filter_complex',';'.join(filters),'-map','[out]']
            if p.audio_mode=='silence': args+=['-an']
            else: args+=['-map',f'{audio_index}:a:0','-af','aresample=48000:async=1:first_pts=0,apad','-c:a','aac']
            result=root/'finished.mp4'
            args+=['-t',str(duration),'-r',str(p.fps),'-c:v','libx264','-preset','fast','-crf','18','-pix_fmt','yuv420p','-movflags','+faststart',str(result)]
            self.command(args); self.check(); os.rename(result,target)
            self.notify(len(tiles)+1,len(tiles)+1,target.name)
        return str(target)
