import copy
from PIL import Image
from rapid_collage.project import CollageProject,Tile
from rapid_collage.model import Item
from rapid_collage.layout import generate
from rapid_collage.render import render
import pytest
from rapid_collage.layout import relative_sizes

def fixture_tiles():
    return [Tile(Item(str(n),'photo',width=w,height=h)) for n,(w,h) in enumerate([(800,400),(400,800),(600,600),(300,800),(900,500),(800,600)])]

def test_layout_deterministic_no_overlap_and_preserves_aspects():
    p=CollageProject(fill_canvas=False,tiles=fixture_tiles(),width=1080,height=1920)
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
    p=CollageProject(fill_canvas=False,tiles=fixture_tiles())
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
    p=CollageProject(fill_canvas=False,tiles=[Tile(Item(str(path),'photo',width=200,height=100))],width=100,height=100,transparent=True)
    p.layout=generate(p)
    image=render(p)
    assert image.getpixel((50,0))[3]==0
    assert image.getpixel((50,50))==(255,0,0,255)
    p.save(tmp_path/'p.json')
    assert CollageProject.load(tmp_path/'p.json').layout==p.layout

@pytest.mark.parametrize('count,size,limits',[(1,(1080,1920),(80,120)),(2,(1920,1080),(100,100)),(6,(1080,1080),(80,120)),(31,(101,607),(90,110))])
def test_hard_size_bounds_preserve_proportions_and_do_not_overlap(count,size,limits):
    tiles=[Tile(Item(str(n),'photo',width=[100,1600,400][n%3],height=[1200,200,400][n%3]),weight=[.1,10,1][n%3]) for n in range(count)]
    p=CollageProject(fill_canvas=False,tiles=tiles,width=size[0],height=size[1],min_tile_percent=limits[0],max_tile_percent=limits[1])
    p.layout=generate(p); smallest,biggest=relative_sizes(p.layout)
    assert smallest>=limits[0]-1e-7 and biggest<=limits[1]+1e-7
    assert p.layout==generate(p)
    for tile in p.tiles:
        x,y,w,h=p.layout[tile.item.id]
        assert x>=-1e-10 and y>=-1e-10 and x+w<=1+1e-10 and y+h<=1+1e-10
        assert abs(w*p.width/(h*p.height)-tile.aspect)<1e-6
    values=list(p.layout.values())
    for i,(x,y,w,h) in enumerate(values):
        for xx,yy,ww,hh in values[i+1:]:
            assert min(x+w,xx+ww)-max(x,xx)<1e-8 or min(y+h,yy+hh)-max(y,yy)<1e-8

def test_range_respects_enlargement_until_cap_and_exclusion():
    tiles=[Tile(Item(str(n),'photo',width=400,height=400)) for n in range(8)]
    p=CollageProject(fill_canvas=False,tiles=tiles,min_tile_percent=80,max_tile_percent=120)
    before=generate(p)[tiles[0].item.id]; tiles[0].weight=10
    p.layout=generate(p); after=p.layout[tiles[0].item.id]
    areas={k:r[2]*r[3] for k,r in p.layout.items()}; average=sum(areas.values())/len(areas)
    assert areas[tiles[0].item.id]/average<=1.2+1e-8
    assert after[2]*after[3]>before[2]*before[3]
    tiles[0].item.excluded=True
    result=generate(p); assert tiles[0].item.id not in result
    assert relative_sizes(result)[0]>=80-1e-7

def test_bounds_persist_and_legacy_projects_keep_existing_layout(tmp_path):
    import json
    p=CollageProject(fill_canvas=False,tiles=fixture_tiles(),min_tile_percent=85,max_tile_percent=115); p.layout=generate(p)
    path=tmp_path/'project.json'; p.save(path); loaded=CollageProject.load(path)
    assert loaded==p and generate(loaded)==p.layout
    data=json.loads(path.read_text()); [data.pop(field) for field in ('limit_tile_sizes','min_tile_percent','max_tile_percent')]
    path.write_text(json.dumps(data)); legacy=CollageProject.load(path)
    assert not legacy.limit_tile_sizes and legacy.layout==p.layout
    data['min_tile_percent']=110; path.write_text(json.dumps(data))
    with pytest.raises(ValueError,match='Tile size limits'): CollageProject.load(path)


@pytest.mark.parametrize('source_canvas',[None,[80,40]])
@pytest.mark.parametrize('rotation',[90,180,270])
def test_tile_rotation_preserves_imported_composition(tmp_path,source_canvas,rotation):
    from rapid_collage.render import tile_image
    path=tmp_path/'orientation.png'
    image=Image.new('RGB',(80,40),'red'); image.paste('blue',(40,0,80,40)); image.save(path)
    tile=Tile(Item(str(path),'photo',width=80,height=40),source_canvas=source_canvas)
    before=tile_image(tile,80,40)
    tile.rotation=rotation
    size=(40,80) if rotation%180 else (80,40)
    assert tile.aspect==size[0]/size[1]
    assert tile_image(tile,*size).tobytes()==before.rotate(-rotation,expand=True).tobytes()


def test_quick_crop_rotation_and_repeated_crop_match_pixels(tmp_path):
    from rapid_collage.render import source_image
    path=tmp_path/'crop.png'
    image=Image.new('RGB',(100,80),'red'); image.paste('blue',(50,0,100,80)); image.save(path)
    tile=Tile(Item(str(path),'photo',width=100,height=80))
    tile.crop_image([.2,.25,.6,.5])
    expected=image.crop((20,20,80,60))
    assert source_image(tile).tobytes()==expected.tobytes()
    assert tile.aspect==1.5
    tile.rotate(90); expected=expected.rotate(-90,expand=True)
    assert source_image(tile).tobytes()==expected.tobytes()
    assert abs(tile.aspect-2/3)<1e-9
    tile.crop_image([0,0,.5,1]); expected=expected.crop((0,0,20,60))
    assert source_image(tile).tobytes()==expected.tobytes()
    p=CollageProject(fill_canvas=False,tiles=[tile]); p.save(tmp_path/'crop.json')
    assert CollageProject.load(tmp_path/'crop.json')==p
    tile.rotate(-90); expected=expected.rotate(90,expand=True)
    assert source_image(tile).tobytes()==expected.tobytes()


def test_quick_crop_after_rapid_source_canvas(tmp_path):
    from rapid_collage.render import source_image
    path=tmp_path/'rapid.png'; Image.new('RGB',(100,200),'orange').save(path)
    tile=Tile(Item(str(path),'photo',width=100,height=200,rotation=90),source_canvas=[160,90])
    expected=source_image(tile).crop((40,0,120,90))
    tile.crop_image([.25,0,.5,1])
    assert source_image(tile).tobytes()==expected.tobytes()
    assert tile.aspect==80/90


@pytest.mark.parametrize('count,dimensions',[(1,(301,501)),(7,(911,573)),(307,(1080,1920)),(1000,(1920,1080))])
def test_filled_mosaic_covers_every_pixel_with_size_bounds(count,dimensions):
    from PIL import ImageDraw
    from rapid_collage.layout import pixel_rect
    tiles=[Tile(Item(str(n),'photo',width=[900,400,800][n%3],height=[400,900,800][n%3])) for n in range(count)]
    p=CollageProject(tiles=tiles,width=dimensions[0],height=dimensions[1],fill_canvas=True,min_tile_percent=80,max_tile_percent=120)
    p.layout=generate(p)
    assert len(p.layout)==count and p.layout==generate(p)
    assert abs(sum(r[2]*r[3] for r in p.layout.values())-1)<1e-9
    low,high=relative_sizes(p.layout); assert low>=80-1e-7 and high<=120+1e-7
    mask=Image.new('L',dimensions); draw=ImageDraw.Draw(mask)
    for rect in p.layout.values():
        x,y,w,h=pixel_rect(rect,*dimensions); draw.rectangle((x,y,x+w-1,y+h-1),fill=255)
    assert mask.getextrema()==(255,255)


def test_fill_render_has_no_background_even_with_panning(tmp_path):
    tiles=[]
    for n,size in enumerate([(100,300),(300,100),(200,200),(100,200),(400,100)]):
        path=tmp_path/f'{n}.png'; Image.new('RGB',size,'red').save(path)
        tiles.append(Tile(Item(str(path),'photo',width=size[0],height=size[1]),pan_x=2,pan_y=-2))
    p=CollageProject(tiles=tiles,width=431,height=319,fill_canvas=True,background='#00ff00')
    p.layout=generate(p)
    assert render(p).convert('RGB').getextrema()==((255,255),(0,0),(0,0))
