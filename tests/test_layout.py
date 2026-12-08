import copy
from PIL import Image
from rapid_collage.project import CollageProject,Tile
from rapid_collage.model import Item
from rapid_collage.layout import generate
from rapid_collage.render import render

def fixture_tiles():
    return [Tile(Item(str(n),'photo',width=w,height=h)) for n,(w,h) in enumerate([(800,400),(400,800),(600,600),(300,800),(900,500),(800,600)])]

def test_layout_deterministic_no_overlap_and_preserves_aspects():
    p=CollageProject(tiles=fixture_tiles(),width=1080,height=1920)
    a=generate(p); assert a==generate(p)
    for tile in p.tiles:
        x,y,w,h=a[tile.item.id]
        assert 0<=x<1 and 0<=y<1 and x+w<=1.000001 and y+h<=1.000001
        assert abs(w*p.width/(h*p.height)-tile.aspect)<1e-6
    values=list(a.values())
    for i,(x,y,w,h) in enumerate(values):
        for xx,yy,ww,hh in values[i+1:]:
            assert min(x+w,xx+ww)-max(x,xx)<1e-8 or min(y+h,yy+hh)-max(y,yy)<1e-8

def test_enlargement_and_exclusion():
    p=CollageProject(tiles=fixture_tiles())
    key=p.tiles[0].item.id
    before=generate(p)[key]
    p.tiles[0].weight=5
    after=generate(p)[key]
    assert after[2]*after[3]>before[2]*before[3]
    p.tiles[1].item.excluded=True
    assert p.tiles[1].item.id not in generate(p)

def test_full_content_background_and_transparency(tmp_path):
    path=tmp_path/'wide.png'
    Image.new('RGB',(200,100),'red').save(path)
    p=CollageProject(tiles=[Tile(Item(str(path),'photo',width=200,height=100))],width=100,height=100,transparent=True)
    p.layout=generate(p)
    image=render(p)
    assert image.getpixel((50,0))[3]==0
    assert image.getpixel((50,50))==(255,0,0,255)
    p.save(tmp_path/'p.json')
    assert CollageProject.load(tmp_path/'p.json').layout==p.layout
