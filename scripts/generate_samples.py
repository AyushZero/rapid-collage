"""Generate synthetic, redistributable mixed-orientation fixtures locally."""
import sys
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from PIL import Image,ImageDraw
from rapid_collage.project import CollageProject,import_media
from rapid_collage.layout import generate
from rapid_collage.media import binary,run

root=Path(sys.argv[1] if len(sys.argv)>1 else 'sample-media').resolve(); root.mkdir(parents=True,exist_ok=True)
paths=[]
for n,(size,color) in enumerate(zip([(480,720),(800,450),(500,500),(320,640),(900,300)],['#df8560','#509c95','#7688bd','#b87eab','#c5ab65'])):
    image=Image.new('RGB',size,color); draw=ImageDraw.Draw(image)
    draw.rectangle((12,12,size[0]-12,size[1]-12),outline='white',width=8)
    draw.text((35,40),f'PHOTO {n+1}',fill='white',font_size=36)
    path=root/f'photo-{n+1}.jpg'; image.save(path); paths.append(path)
for seconds in (5,10):
    path=root/f'video-{seconds}s.mp4'
    run([binary('ffmpeg'),'-y','-v','error','-f','lavfi','-i',f'testsrc2=size=320x240:rate=30:duration={seconds}',
         '-f','lavfi','-i',f'sine=frequency=440:duration={seconds}','-c:v','libx264','-c:a','aac','-shortest',str(path)])
    paths.append(path)
project=CollageProject(tiles=import_media(paths),width=1080,height=1080,duration_mode='longest')
project.layout=generate(project); project.save(root/'demo.collage.json')
print(root/'demo.collage.json')
