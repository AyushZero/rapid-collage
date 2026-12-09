"""Seeded slicing-tree mosaics with proportional, uncropped leaf rectangles."""
import copy
import math
import random
from dataclasses import dataclass

@dataclass
class Node:
    aspect: float
    identity: str|None=None
    direction: str=''
    a: object=None
    b: object=None

def tree(tiles,target,rng,attempt):
    if len(tiles)==1: return Node(tiles[0].aspect,tiles[0].item.id)
    total=sum(t.weight for t in tiles)
    cumulative=0; cut=1
    for n,t in enumerate(tiles[:-1],1):
        cumulative+=t.weight; cut=n
        if cumulative>=total*.5: break
    share=sum(t.weight for t in tiles[:cut])/total
    direction='x' if (target>1 if attempt==0 else rng.random()<max(.2,min(.8,target/(target+1)))) else 'y'
    if direction=='x': ta,tb=target*share,target*(1-share)
    else: ta,tb=target/share,target/(1-share)
    a=tree(tiles[:cut],ta,rng,attempt); b=tree(tiles[cut:],tb,rng,attempt)
    aspect=a.aspect+b.aspect if direction=='x' else 1/(1/a.aspect+1/b.aspect)
    return Node(aspect,direction=direction,a=a,b=b)

def rectangles(node,x,y,w,h,result):
    if node.identity:
        result[node.identity]=[x,y,w,h]; return
    if node.direction=='x':
        fraction=node.a.aspect/(node.a.aspect+node.b.aspect)
        rectangles(node.a,x,y,w*fraction,h,result)
        rectangles(node.b,x+w*fraction,y,w*(1-fraction),h,result)
    else:
        fraction=node.b.aspect/(node.a.aspect+node.b.aspect)
        rectangles(node.a,x,y,w,h*fraction,result)
        rectangles(node.b,x,y+h*fraction,w,h*(1-fraction),result)

def relative_sizes(layout):
    areas=[r[2]*r[3] for r in layout.values()]
    if not areas or sum(areas)<=0: return 0,0
    average=sum(areas)/len(areas)
    return min(areas)/average*100,max(areas)/average*100

def bounded_shares(tiles,minimum,maximum):
    """Project requested weights onto feasible relative-area limits without changing weights."""
    count=len(tiles); lower=minimum/100/count; upper=maximum/100/count
    lo,hi=0,1/min(t.weight for t in tiles)
    for _ in range(64):
        scale=(lo+hi)/2
        if sum(max(lower,min(upper,t.weight*scale)) for t in tiles)<1: lo=scale
        else: hi=scale
    values={t.item.id:max(lower,min(upper,t.weight*(lo+hi)/2)) for t in tiles}
    total=sum(values.values())
    return {k:v/total for k,v in values.items()}

def bounded_candidates(tiles,desired,target,seed,cancel):
    """Proportional shelf packings guarantee area bounds when slicing trees cannot.

    All rectangles share a final uniform scale; gaps are preferable to silent crops.
    Transposing the packing creates both horizontal and vertical arrangements.
    """
    rng=random.Random(seed)
    for transposed in (False,True):
        aspect=1/target if transposed else target
        shapes=[]
        for t in tiles:
            w=math.sqrt(desired[t.item.id]*t.aspect); h=math.sqrt(desired[t.item.id]/t.aspect)
            shapes.append((t.item.id,h if transposed else w,w if transposed else h))
        for attempt in range(24):
            if cancel is not None and cancel.is_set(): return
            ordered=sorted(shapes,key=lambda s:-s[2]) if attempt==0 else list(shapes)
            if attempt: rng.shuffle(ordered)
            width=max(max(s[1] for s in shapes),math.sqrt(aspect)*(.55+attempt%12*.14))
            x=y=row_height=used_width=0; packed={}
            for identity,w,h in ordered:
                if x and x+w>width+1e-12: y+=row_height; x=0; row_height=0
                packed[identity]=[x,y,w,h]; x+=w; row_height=max(row_height,h); used_width=max(used_width,x)
            height=y+row_height; scale=min(aspect/used_width,1/height)
            dx=(1-used_width*scale/aspect)/2; dy=(1-height*scale)/2
            result={k:[dx+x*scale/aspect,dy+y*scale,w*scale/aspect,h*scale] for k,(x,y,w,h) in packed.items()}
            if transposed: result={k:[y,x,h,w] for k,(x,y,w,h) in result.items()}
            yield result

def filled_layout(tiles,desired,target,seed,cancel):
    """Partition the entire canvas; optimize source retention, never leave shelf gaps."""
    best=None; best_score=float('inf')
    rng=random.Random(seed)
    for attempt in range(16):
        if cancel is not None and cancel.is_set(): return {}
        result={}
        def split(items,x,y,w,h):
            if len(items)==1:
                result[items[0].item.id]=[x,y,w,h]; return
            area=sum(desired[t.item.id] for t in items)
            # Similar orientations cluster; alternative seeded orders break long rows.
            ordered=sorted(items,key=lambda t:t.aspect)
            if attempt%3==1: ordered.reverse()
            if attempt%3==2: rng.shuffle(ordered)
            cumulative=0; cut=1
            for i,t in enumerate(ordered[:-1],1):
                cumulative+=desired[t.item.id]; cut=i
                if cumulative>=area/2: break
            a,b=ordered[:cut],ordered[cut:]
            fraction=sum(desired[t.item.id] for t in a)/area
            candidates=[]
            for vertical in (True,False):
                aw,ah=(w*fraction,h) if vertical else (w,h*fraction)
                bw,bh=(w*(1-fraction),h) if vertical else (w,h*(1-fraction))
                cost=0
                for group,gw,gh in ((a,aw,ah),(b,bw,bh)):
                    # Approximate each group's eventual tile proportions.
                    mean=sum(math.log(t.aspect)*desired[t.item.id] for t in group)/sum(desired[t.item.id] for t in group)
                    cost+=abs(math.log(gw*target/gh)-mean)
                candidates.append((cost,vertical))
            vertical=min(candidates)[1]
            if attempt and rng.random()<.12: vertical=not vertical
            if vertical:
                split(a,x,y,w*fraction,h); split(b,x+w*fraction,y,w*(1-fraction),h)
            else:
                split(a,x,y,w,h*fraction); split(b,x,y+h*fraction,w,h*(1-fraction))
        split(tiles,0,0,1,1)
        # Reassign equally weighted photos to the closest-shaped available cells.
        # Sorting log-aspects minimizes total absolute log-aspect error in each group.
        groups={}
        for tile in tiles: groups.setdefault(tile.weight,[]).append(tile)
        for group in groups.values():
            cells=sorted([result[t.item.id] for t in group],key=lambda r:r[2]*target/r[3])
            for tile,cell in zip(sorted(group,key=lambda t:t.aspect),cells): result[tile.item.id]=cell
        score=sum(desired[t.item.id]*(1-min(t.aspect/(result[t.item.id][2]*target/result[t.item.id][3]),
                   (result[t.item.id][2]*target/result[t.item.id][3])/t.aspect)) for t in tiles)
        if score<best_score: best,best_score=result,score
    return best

def generate(project,cancel=None,attempts=128):
    tiles=project.included()
    if not tiles: return {}
    rng=random.Random(project.seed)
    target=project.width/project.height
    total=sum(t.weight for t in tiles)
    limited=project.limit_tile_sizes
    desired=bounded_shares(tiles,project.min_tile_percent,project.max_tile_percent) if limited else {t.item.id:t.weight/total for t in tiles}
    if project.fill_canvas:
        varied=[copy.copy(t) for t in tiles]
        for tile in varied: tile.weight*=rng.uniform(.8,1.2)
        desired=bounded_shares(varied,project.min_tile_percent,project.max_tile_percent) if limited else {t.item.id:t.weight/sum(v.weight for v in varied) for t in varied}
        return filled_layout(tiles,desired,target,project.seed,cancel)
    best=None; score=float('inf')
    def consider(candidate):
        nonlocal best,score
        if limited:
            smallest,biggest=relative_sizes(candidate)
            if smallest<project.min_tile_percent-1e-7 or biggest>project.max_tile_percent+1e-7: return
        area=sum(r[2]*r[3] for r in candidate.values())
        mismatch=sum(math.log(max(1e-12,r[2]*r[3]/area)/desired[k])**2 for k,r in candidate.items())/len(tiles)
        tiny=sum(r[2]*r[3]<.25/len(tiles) for r in candidate.values())/len(tiles)
        value=8*(1-area)+.3*mismatch+.3*tiny
        if value<score: best,score=candidate,value
    for attempt in range(min(attempts,max(16,8192//len(tiles)))):
        if cancel is not None and cancel.is_set(): return {}
        ordered=list(tiles)
        if attempt: rng.shuffle(ordered)
        node=tree(ordered,target,rng,attempt)
        if node.aspect>=target: w,h=1,target/node.aspect
        else: w,h=node.aspect/target,1
        candidate={}; rectangles(node,(1-w)/2,(1-h)/2,w,h,candidate)
        consider(candidate)
    if limited:
        for candidate in bounded_candidates(tiles,desired,target,project.seed,cancel): consider(candidate)
    if cancel is not None and cancel.is_set(): return {}
    return best

def pixel_rect(rect,width,height):
    x,y,w,h=rect
    left,top=round(x*width),round(y*height)
    right,bottom=round((x+w)*width),round((y+h)*height)
    return left,top,max(1,right-left),max(1,bottom-top)
