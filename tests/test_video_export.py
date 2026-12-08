import threading
from pathlib import Path
import pytest
from rapid_collage.media import binary,run,probe,video_frame
from rapid_collage.model import Item
from rapid_collage.project import Tile,CollageProject
from rapid_collage.video_export import CollageExporter

@pytest.fixture
def media(tmp_path):
    a=tmp_path/'long.mp4'; b=tmp_path/'short.mp4'
    for path,duration in [(a,10),(b,5)]:
        run([binary('ffmpeg'),'-v','error','-f','lavfi','-i',f'testsrc2=size=80x60:rate=10:duration={duration}',
             '-f','lavfi','-i',f'sine=frequency=440:duration={duration}','-shortest','-c:v','libx264','-c:a','aac',str(path)])
    tiles=[Tile(Item(str(path),'video',width=80,height=60,duration=duration)) for path,duration in [(a,10),(b,5)]]
    p=CollageProject(tiles=tiles,width=160,height=60,fps=30)
    p.layout={tiles[0].item.id:[0,0,.5,1],tiles[1].item.id:[.5,0,.5,1]}
    return p

@pytest.mark.parametrize('mode,expected',[('shortest',5),('longest',10)])
def test_shortest_and_longest_loop(media,tmp_path,mode,expected):
    media.duration_mode=mode
    out=tmp_path/'out.mp4'
    CollageExporter(media,threading.Event()).render_video(out)
    assert probe(str(out))[:2]==(160,60)
    assert abs(probe(str(out))[2]-expected)<.08
    assert not probe(str(out))[3]

def test_trim_loop_and_selected_audio(media,tmp_path):
    from PIL import ImageChops,ImageStat
    media.duration_mode='custom'; media.custom_duration=3
    media.tiles[1].item.trim_start=1; media.tiles[1].item.trim_end=2
    media.audio_mode='clip'; media.audio_source=media.tiles[1].item.id
    out=tmp_path/'loop.mp4'; CollageExporter(media,threading.Event()).render_video(out)
    assert probe(str(out))[3]
    a=video_frame(str(out),.2,160).crop((80,0,160,60)); b=video_frame(str(out),1.2,160).crop((80,0,160,60))
    assert sum(ImageStat.Stat(ImageChops.difference(a,b)).mean)/3<7

def test_hold_and_music(media,tmp_path):
    media.duration_mode='custom'; media.custom_duration=2
    media.tiles[0].item.trim_end=.5; media.tiles[0].end_mode='hold'
    media.audio_mode='music'; media.music=media.tiles[1].item.path
    out=tmp_path/'held.mp4'; CollageExporter(media,threading.Event()).render_video(out)
    assert probe(str(out))[3] and abs(probe(str(out))[2]-2)<.08


def test_cancellation_and_source_collision(media,tmp_path):
    from rapid_collage.export import Cancelled
    source=Path(media.tiles[0].item.path); before=source.read_bytes()
    with pytest.raises(ValueError): CollageExporter(media,threading.Event()).render_video(source)
    assert source.read_bytes()==before
    cancel=threading.Event(); cancel.set(); target=tmp_path/'cancelled.mp4'
    with pytest.raises(Cancelled): CollageExporter(media,cancel).render_video(target)
    assert not target.exists()


def test_still_preview_and_encoded_crop_geometry_agree(media,tmp_path):
    from PIL import ImageChops,ImageStat
    from rapid_collage.render import render
    media.duration_mode='custom'; media.custom_duration=.3
    media.tiles[0].item.rotation=90; media.tiles[0].crop=True
    media.tiles[0].zoom=1.4; media.tiles[0].pan_x=.15
    expected=render(media,time=0).convert('RGB')
    out=tmp_path/'geometry.mp4'; CollageExporter(media,threading.Event()).render_video(out)
    actual=video_frame(str(out),0,160)
    assert sum(ImageStat.Stat(ImageChops.difference(expected,actual)).mean)/3<12
