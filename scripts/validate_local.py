"""Generate UI captures and measured synthetic workload results; no user media needed."""
import sys,time,json,tempfile,copy
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]; sys.path.insert(0,str(ROOT))
from PIL import Image
from PySide6.QtWidgets import QApplication
from PySide6.QtCore import QPoint
APP='rapid-collage'
PACKAGE='rapid_collage'
out=ROOT/'sample-output'; out.mkdir(exist_ok=True)
metrics={'application':APP,'items':1000,'synthetic':True}
app=QApplication([])
def pump(seconds):
    until=time.monotonic()+seconds
    while time.monotonic()<until: app.processEvents(); time.sleep(.01)
with tempfile.TemporaryDirectory(prefix='rapid-validation-') as tmp:
    tmp=Path(tmp); paths=[]
    image=Image.new('RGB',(96,128),'#438d9b')
    for n in range(1000):
        path=tmp/f'{n:04d}.jpg'; image.save(path); paths.append(path)
    if APP=='rapid-batch':
        from rapid_batch.app import MainWindow,STYLE
        from rapid_batch.model import Project,discover
        start=time.perf_counter(); items=discover(tmp); metrics['discovery_seconds']=time.perf_counter()-start
        w=MainWindow(recover=False); w.recovery_path=tmp/'recovery.rapid.json'
        project=Project.load(ROOT/'sample-media/sample.rapid.json'); w.set_project(project,None)
    elif APP=='rapid-beat-sync':
        from rapid_beat_sync.beat_app import BeatWindow,STYLE
        from rapid_beat_sync.beat_model import BeatProject,BeatClip
        from rapid_beat_sync.model import Item
        from rapid_beat_sync.matching import match
        project=BeatProject(duration=1000,end=1000,markers=list(range(1,1000)),clips=[BeatClip(Item(str(paths[n]),'video',duration=1+n%10/10)) for n in range(1000)])
        start=time.perf_counter(); match(project); metrics['1000_by_1000_matching_seconds']=time.perf_counter()-start
        assert len(project.assignments)==1000
        w=BeatWindow(recover=False); w.recovery=tmp/'recovery.beat.json'; w.open_path(str(ROOT/'sample-media/beat-demo/demo.beat.json'))
        w.path=None
    elif APP=='rapid-collage':
        from rapid_collage.app import CollageWindow,STYLE
        from rapid_collage.project import CollageProject,import_media
        from rapid_collage.layout import generate
        start=time.perf_counter(); tiles=import_media(paths); metrics['import_seconds']=time.perf_counter()-start
        project=CollageProject(tiles=tiles)
        start=time.perf_counter(); layout=generate(project); metrics['layout_seconds']=time.perf_counter()-start
        assert len(layout)==1000
        w=CollageWindow(recover=False); w.recovery=tmp/'recovery.collage.json'
        w.project=CollageProject.load(ROOT/'sample-media/demo.collage.json'); w.refresh(False); w.request_preview(False)
    else:
        from rapid_classifier.app import ClassifierWindow,STYLE
        from rapid_classifier.catalog import Catalog
        from rapid_classifier.graph import graph_data,calculate_layout
        catalog=Catalog(tmp/'scale.sqlite'); start=time.perf_counter(); catalog.import_paths(paths); metrics['import_seconds']=time.perf_counter()-start
        tag=catalog.create_tag('Friends'); child=catalog.create_tag('Aditi',tag)
        for row in catalog.all_media(): catalog.assign(row['id'],[child])
        start=time.perf_counter(); rows=catalog.query([tag]); metrics['descendant_query_seconds']=time.perf_counter()-start; assert len(rows)==1000
        start=time.perf_counter(); nodes,edges,cached=graph_data(catalog); positions=calculate_layout(nodes,edges,cached)
        metrics['graph_seconds']=time.perf_counter()-start; assert len(positions)==1002
        w=ClassifierWindow(ROOT/'sample-media/demo.sqlite')
    app.setStyleSheet(STYLE); w.resize(1450,850); w.show(); pump(4)
    w.grab().save(str(out/'desktop-normal.png'))
    w.resize(1366,640); pump(1); w.grab().save(str(out/'desktop-short.png'))
    metrics['short_window_actual_size']=[w.width(),w.height()]
    if hasattr(w,'strip'):
        metrics['filmstrip_bottom']=w.strip.mapTo(w,QPoint(0,w.strip.height())).y()
        assert metrics['filmstrip_bottom']<=w.height()
    if APP=='rapid-media-classifier':
        w.show_graph(); pump(3); w.grab().save(str(out/'graph.png'))
    if hasattr(w,'loader'): metrics['preview_cache_limit_bytes']=w.loader.budget
    w.close(); pump(.1)
(out/'measurements.json').write_text(json.dumps(metrics,indent=2),encoding='utf-8')
print(json.dumps(metrics))
