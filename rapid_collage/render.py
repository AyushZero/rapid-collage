from PIL import Image,ImageOps
from .media import read_photo,video_frame,render_photo
from .layout import pixel_rect

def background(project,width,height,transparent=True):
    color=(0,0,0,0) if project.transparent and transparent else project.background
    result=Image.new('RGBA',(width,height),color)
    if project.background_image:
        image,_=read_photo(project.background_image,max(width,height))
        result.alpha_composite(ImageOps.fit(image.convert('RGBA'),(width,height),method=Image.Resampling.LANCZOS))
    return result

def source_image(tile,width=1800,height=1800,time=0,preview=False):
    item=tile.item
    if item.is_photo:
        if tile.source_canvas:
            scale=min(1,max(width,height)/max(tile.source_canvas)) if preview else 1
            image=render_photo(item,max(1,round(tile.source_canvas[0]*scale)),max(1,round(tile.source_canvas[1]*scale)))
        elif item.frame_time is not None:
            image=video_frame(item.path,item.frame_time,1280 if preview else None)
            if item.rotation%360: image=image.rotate(-item.rotation,expand=True)
        else:
            image,_=read_photo(item.path,1800 if preview else None)
            if item.rotation%360: image=image.rotate(-item.rotation,expand=True)
    else:
        length=max(.001,item.length())
        position=time%length if tile.end_mode=='loop' else min(time,max(0,length-1/30))
        image=video_frame(item.path,item.trim_start+position,1280 if preview else None)
        if tile.source_canvas:
            # Apply the same source canvas transform as a Rapid Batch export.
            from .geometry import for_item
            p=for_item(item,item.width,item.height,*tile.source_canvas)
            if item.rotation%360: image=image.rotate(-item.rotation,expand=True)
            image=image.resize((p.width,p.height),Image.Resampling.LANCZOS)
            base=Image.new('RGB',tuple(tile.source_canvas),'black'); base.paste(image,(p.left,p.top)); image=base
        elif item.rotation%360: image=image.rotate(-item.rotation,expand=True)
    if tile.rotation: image=image.rotate(-tile.rotation,expand=True)
    if tile.image_crop: image=image.crop(crop_bounds(tile.image_crop,*image.size))
    return image

def crop_bounds(rect,width,height):
    x,y,w,h=rect
    left=max(0,min(width-1,round(x*width))); top=max(0,min(height-1,round(y*height)))
    return left,top,max(left+1,min(width,round((x+w)*width))),max(top+1,min(height,round((y+h)*height)))

def tile_image(tile,width,height,time=0,preview=False,fill_canvas=False):
    image=source_image(tile,width,height,time,preview)
    scale=(max if tile.crop or fill_canvas else min)(width/image.width,height/image.height)*tile.zoom
    w,h=max(1,round(image.width*scale)),max(1,round(image.height*scale))
    image=image.resize((w,h),Image.Resampling.LANCZOS).convert('RGBA')
    result=Image.new('RGBA',(width,height),(0,0,0,0))
    x,y=round((width-w)/2+tile.pan_x*width),round((height-h)/2+tile.pan_y*height)
    if fill_canvas: x,y=max(width-w,min(0,x)),max(height-h,min(0,y))
    result.alpha_composite(image,(x,y))
    return result

def render(project,width=None,height=None,preview=False,time=0,errors=None,cancel=None):
    width,height=width or project.width,height or project.height
    result=background(project,width,height)
    for tile in project.included():
        if cancel is not None and cancel.is_set(): return result
        if tile.item.id not in project.layout: continue
        x,y,w,h=pixel_rect(project.layout[tile.item.id],width,height)
        try: result.alpha_composite(tile_image(tile,w,h,time,preview,project.fill_canvas),(x,y))
        except Exception as exc:
            if errors is None: raise
            errors.append(f'{tile.item.path}: {exc}')
    return result
