from PIL import Image
from rapid_collage.project import CollageProject,Tile,import_media,import_rapid
from rapid_collage.model import Item,Project

def test_import_persistence_and_orientation(tmp_path):
    path=tmp_path/'portrait.jpg'; Image.new('RGB',(100,200),'red').save(path)
    tiles=import_media([path,path])
    assert len(tiles)==1 and tiles[0].aspect==.5 and not tiles[0].crop
    project=CollageProject(tiles=tiles)
    project.save(tmp_path/'project.json')
    assert CollageProject.load(tmp_path/'project.json')==project

def test_rapid_import_preserves_decisions(tmp_path):
    item=Item('image.jpg','photo',rotation=90,x=.2,zoom=1.5)
    rapid=Project(items=[item],width=1080,height=1920)
    rapid.save(tmp_path/'rapid.json')
    tile=import_rapid(tmp_path/'rapid.json')[0]
    assert tile.source_canvas==[1080,1920] and tile.item.rotation==90 and tile.item.x==.2
    assert Project.load(tmp_path/'rapid.json')==rapid

def test_video_duration_modes():
    p=CollageProject(tiles=[Tile(Item('a.mp4','video',duration=10)),Tile(Item('b.mp4','video',duration=5))])
    assert p.duration()==5
    p.duration_mode='longest'; assert p.duration()==10
    p.duration_mode='custom'; p.custom_duration=7; assert p.duration()==7
