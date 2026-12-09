import time
from PIL import Image
from PySide6.QtWidgets import QApplication
from PySide6.QtCore import QPoint
from rapid_collage.app import CollageWindow,STYLE
from rapid_collage.project import import_media

def test_tile_size_controls_regenerate_undo_and_persist(tmp_path):
    from rapid_collage.layout import relative_sizes
    from rapid_collage.project import CollageProject
    app=QApplication.instance(); paths=[]
    for n,size in enumerate([(80,400),(400,80),(200,200),(300,200)]):
        path=tmp_path/f'{n}.png'; Image.new('RGB',size,'orange').save(path); paths.append(path)
    w=CollageWindow(recover=False); w.recovery=tmp_path/'recovery.collage.json'; w.append_tiles(import_media(paths)); w.request_preview(False); w.show()
    try:
        wait(app,lambda:bool(w.project.layout))
        assert w.limit_sizes.isChecked()
        w.min_size.setValue(80); w.max_size.setValue(120)
        assert not w.project.layout  # An immediate export must recompute instead of using stale rectangles.
        w.generate_button.click()
        wait(app,lambda:relative_sizes(w.project.layout)[0]>=80-1e-7 and relative_sizes(w.project.layout)[1]<=120+1e-7)
        assert w.project.min_tile_percent==80 and w.project.max_tile_percent==120
        assert 'Current range' in w.size_range.text()
        w.save(); w.save_pool.waitForDone(); loaded=CollageProject.load(w.recovery)
        assert loaded.min_tile_percent==80 and loaded.max_tile_percent==120
        w.undo(); assert w.project.max_tile_percent==200
        w.undo(True); assert w.project.max_tile_percent==120
        w.limit_sizes.setChecked(False); assert not w.project.limit_tile_sizes and not w.min_size.isEnabled()
    finally: w.close()

def test_new_project_starts_empty_and_preserves_previous(tmp_path):
    from rapid_collage.project import CollageProject
    app=QApplication.instance(); path=tmp_path/'old.jpg'; Image.new('RGB',(200,100),'red').save(path)
    w=CollageWindow(recover=False); w.recovery=tmp_path/'recovery.collage.json'; w.append_tiles(import_media([path])); w.request_preview(False); w.resize(1366,640); w.show()
    try:
        wait(app,lambda:bool(w.project.layout)); w.new_project(); wait(app,lambda:not w.project.tiles)
        assert w.width()<=1366 and w.strip.mapTo(w,QPoint(0,w.strip.height())).y()<w.height()
        assert w.path is None and not w.selection and not w.history and w.strip.count()==0
        assert len(CollageProject.load(w.last_project_backup).tiles)==1
        w.save_pool.waitForDone(); assert not CollageProject.load(w.recovery).tiles
        new=tmp_path/'new.jpg'; Image.new('RGB',(100,200),'blue').save(new); w.append_tiles(import_media([new])); assert len(w.project.tiles)==1
    finally: w.close()

def wait(app,condition):
    end=time.monotonic()+10
    while time.monotonic()<end:
        app.processEvents()
        if condition(): return
        time.sleep(.02)
    assert condition()

def test_selection_exclusion_resize_and_small_window(tmp_path):
    app=QApplication.instance() or QApplication([]); app.setStyleSheet(STYLE)
    paths=[]
    for n,size in enumerate([(200,100),(100,300),(300,200)]):
        p=tmp_path/f'{n}.jpg'; Image.new('RGB',size,'red').save(p); paths.append(p)
    w=CollageWindow(recover=False); w.recovery=tmp_path/'recovery.json'; w.append_tiles(import_media(paths)); w.request_preview(False); w.resize(1400,650); w.show()
    try:
        wait(app,lambda:w.canvas.image is not None and len(w.project.layout)==3)
        first=w.project.tiles[0]; w.select(first.item.id); w.resize_selected(1.4)
        assert first.weight==1.4
        w.exclude.setChecked(True); w.generate_button.click()
        wait(app,lambda:len(w.project.layout)==2)
        assert first.item.excluded
        w.undo(); assert not w.project.tiles[0].item.excluded
        assert w.strip.mapTo(w,QPoint(0,w.strip.height())).y()<=w.height()
    finally: w.close()


def test_actual_combined_preview_playback(tmp_path):
    from rapid_collage.media import binary,run
    app=QApplication.instance() or QApplication([])
    video=tmp_path/'motion.mp4'; photo=tmp_path/'photo.png'
    run([binary('ffmpeg'),'-v','error','-f','lavfi','-i','testsrc2=size=96x64:rate=30:duration=2','-c:v','libx264',str(video)])
    Image.new('RGB',(64,96),'orange').save(photo)
    w=CollageWindow(recover=False); w.recovery=tmp_path/'recovery.json'
    w.append_tiles(import_media([photo,video])); w.request_preview(False); w.show()
    try:
        wait(app,lambda:len(w.project.layout)==2 and w.canvas.image is not None)
        w.video_preview(); wait(app,lambda:w.render_cancel is None and w.player.position()>100)
        assert w.viewer.currentWidget() is w.video_widget
        w.edit_layout(); assert w.viewer.currentWidget() is w.canvas
    finally: w.close()


def test_proxy_cache_and_edit_invalidation(tmp_path,monkeypatch):
    from rapid_collage.video_export import CollageExporter
    app=QApplication.instance() or QApplication([])
    path=tmp_path/'still.png'; Image.new('RGB',(160,90),'blue').save(path)
    w=CollageWindow(recover=False); w.recovery=tmp_path/'recovery.json'; w.append_tiles(import_media([path])); w.request_preview(False); w.show()
    calls=[]
    def fake_render(self,target,*args):
        calls.append(target); target.write_bytes(b'proxy-placeholder'); return str(target)
    monkeypatch.setattr(CollageExporter,'render_video',fake_render)
    try:
        wait(app,lambda:w.canvas.image is not None and bool(w.project.layout))
        w.video_preview(); wait(app,lambda:w.render_cancel is None)
        w.video_preview(); assert len(calls)==1
        w.change(lambda:setattr(w.project,'background','#ffffff'),False)
        wait(app,lambda:w.preview_cancel is None or w.canvas.image is not None)
        w.video_preview(); wait(app,lambda:w.render_cancel is None)
        assert len(calls)==2 and calls[0]!=calls[1]
    finally: w.close()


def test_manual_generation_rotation_and_busy_feedback(tmp_path,monkeypatch):
    import threading
    import rapid_collage.app as module
    app=QApplication.instance(); path=tmp_path/'photo.png'
    Image.new('RGB',(180,90),'orange').save(path)
    w=CollageWindow(recover=False); w.recovery=tmp_path/'recovery.json'; w.show()
    release=threading.Event(); original=module.render; calls=[]
    def slow_render(*args,**kwargs):
        calls.append(1); release.wait(5); return original(*args,**kwargs)
    monkeypatch.setattr(module,'render',slow_render)
    try:
        w.append_tiles(import_media([path])); app.processEvents()
        assert not calls and w.canvas.image is None
        w.rotate_right.click(); assert w.project.tiles[0].rotation==90
        w.rotate_left.click(); assert w.project.tiles[0].rotation==0
        w.rotate_left.click(); assert w.project.tiles[0].rotation==270
        w.min_size.setValue(80); w.max_size.setValue(120)
        assert not calls and 'pending' in w.preview_status.text()
        w.generate_button.click()
        assert w.preview_progress.isVisible() and not w.generate_button.isEnabled()
        release.set(); wait(app,lambda:w.canvas.image is not None)
        assert w.preview_status.text()=='Preview ready' and not w.preview_progress.isVisible()
        assert len(calls)==1 and w.canvas.project.tiles[0].rotation==270
        image=w.canvas.image.cacheKey(); w.rotate_right.click(); app.processEvents()
        assert len(calls)==1 and w.canvas.image.cacheKey()==image and not w.project.layout
        w.generate_button.click(); wait(app,lambda:w.preview_cancel is None)
        assert len(calls)==2 and w.canvas.project.tiles[0].rotation==0
        w.undo(); assert w.project.tiles[0].rotation==270
        w.save(); w.save_pool.waitForDone()
        from rapid_collage.project import CollageProject
        assert CollageProject.load(w.recovery).tiles[0].rotation==270
    finally: release.set(); w.close()
