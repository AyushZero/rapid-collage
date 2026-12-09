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


def test_quick_adjustment_drag_rotate_undo_navigation_and_save(tmp_path):
    from PySide6.QtTest import QTest
    from PySide6.QtCore import Qt,QPoint
    from rapid_collage.adjustment import AdjustmentDialog
    from rapid_collage.project import CollageProject
    app=QApplication.instance(); paths=[]
    for n in range(3):
        path=tmp_path/f'{n}.png'; Image.new('RGB',(300,200),'orange').save(path); paths.append(path)
    w=CollageWindow(recover=False); w.recovery=tmp_path/'recovery.json'; w.append_tiles(import_media(paths)); w.show()
    d=AdjustmentDialog(w); d.resize(900,500); d.show(); d.activateWindow()
    try:
        wait(app,lambda:d.view.image is not None)
        assert d.view.height()>d.height()*.5
        rect=d.view.image_rect()
        start=QPoint(round(rect.left()+rect.width()*.25),round(rect.top()+rect.height()*.25))
        end=QPoint(round(rect.left()+rect.width()*.75),round(rect.top()+rect.height()*.75))
        QTest.mousePress(d.view,Qt.MouseButton.LeftButton,pos=start)
        QTest.mouseMove(d.view,end)
        QTest.mouseRelease(d.view,Qt.MouseButton.LeftButton,pos=end)
        crop=list(w.project.tiles[0].image_crop)
        assert abs(crop[2]-.5)<.01 and abs(crop[3]-.5)<.01
        assert not w.project.layout and w.canvas.image is None
        d.rotate_right.click(); assert w.project.tiles[0].rotation==90
        d.undo_button.click(); assert w.project.tiles[0].rotation==0 and w.project.tiles[0].image_crop==crop
        QTest.keyClick(d,Qt.Key.Key_Right); app.processEvents(); assert d.index==1
        wait(app,lambda:d.view.image is not None)
        d.rotate_left.click(); assert w.project.tiles[1].rotation==270
        QTest.keyClick(d,Qt.Key.Key_Left); app.processEvents(); assert d.index==0
        assert w.project.tiles[0].image_crop==crop
        d.undo_button.click(); assert d.index==1 and w.project.tiles[1].rotation==0
        d.undo_button.click(); assert d.index==0 and w.project.tiles[0].image_crop is None
        d.crop([.1,.1,.8,.8]); d.accept(); w.save_pool.waitForDone()
        assert CollageProject.load(w.recovery).tiles[0].image_crop==[.1,.1,.8,.8]
        assert len(d.cache)<=3
    finally:
        if not d.closed: d.reject()
        w.close()


def test_quick_adjustment_missing_photo_navigation_and_click_guard(tmp_path):
    from rapid_collage.adjustment import AdjustmentDialog
    from PySide6.QtTest import QTest
    from PySide6.QtCore import Qt
    app=QApplication.instance(); paths=[]
    for n in range(2):
        path=tmp_path/f'{n}.png'; Image.new('RGB',(100,200),'blue').save(path); paths.append(path)
    w=CollageWindow(recover=False); w.recovery=tmp_path/'recovery.json'; w.append_tiles(import_media(paths))
    paths[0].unlink()
    d=AdjustmentDialog(w); d.show()
    try:
        wait(app,lambda:'Could not load' in d.view.message)
        assert not d.rotate_right.isEnabled()
        d.next.click(); wait(app,lambda:d.view.image is not None)
        QTest.mouseClick(d.view,Qt.MouseButton.LeftButton,pos=d.view.image_rect().center().toPoint())
        assert w.project.tiles[1].image_crop is None and not d.history
        assert not d.next.isEnabled()
        d.previous.click(); assert 'Could not load' in d.view.message
    finally: d.reject(); w.close()


def test_fill_canvas_toggle_generates_full_coverage_and_persists(tmp_path):
    from rapid_collage.project import CollageProject
    app=QApplication.instance(); paths=[]
    for n,size in enumerate([(300,100),(100,300),(200,200)]):
        path=tmp_path/f'{n}.png'; Image.new('RGB',size,'red').save(path); paths.append(path)
    w=CollageWindow(recover=False); w.recovery=tmp_path/'recovery.json'; w.append_tiles(import_media(paths)); w.show()
    try:
        w.fill_canvas.setChecked(False); w.fill_canvas.setChecked(True)
        assert not w.project.layout and w.canvas.image is None
        w.generate_button.click(); wait(app,lambda:w.canvas.image is not None)
        assert abs(sum(r[2]*r[3] for r in w.project.layout.values())-1)<1e-9
        w.save(); w.save_pool.waitForDone(); assert CollageProject.load(w.recovery).fill_canvas
    finally: w.close()
