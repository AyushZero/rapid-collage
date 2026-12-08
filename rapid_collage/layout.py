"""Seeded slicing-tree mosaics with proportional, uncropped leaf rectangles."""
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

def generate(project,cancel=None,attempts=128):
    tiles=project.included()
    if not tiles: return {}
    rng=random.Random(project.seed)
    target=project.width/project.height
    total=sum(t.weight for t in tiles)
    desired={t.item.id:t.weight/total for t in tiles}
    best=None; score=float('inf')
    for attempt in range(min(attempts,max(16,8192//len(tiles)))):
        if cancel is not None and cancel.is_set(): return {}
        ordered=list(tiles)
        if attempt: rng.shuffle(ordered)
        node=tree(ordered,target,rng,attempt)
        if node.aspect>=target: w,h=1,target/node.aspect
        else: w,h=node.aspect/target,1
        candidate={}; rectangles(node,(1-w)/2,(1-h)/2,w,h,candidate)
        area=w*h
        mismatch=sum(math.log(max(1e-12,r[2]*r[3]/area)/desired[k])**2 for k,r in candidate.items())/len(tiles)
        tiny=sum(r[2]*r[3]<.25/len(tiles) for r in candidate.values())/len(tiles)
        value=8*(1-area)+.3*mismatch+.3*tiny
        if value<score: best,score=candidate,value
    return best

def pixel_rect(rect,width,height):
    x,y,w,h=rect
    left,top=round(x*width),round(y*height)
    right,bottom=round((x+w)*width),round((y+h)*height)
    return left,top,max(1,right-left),max(1,bottom-top)
