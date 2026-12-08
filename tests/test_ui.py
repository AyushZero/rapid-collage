import time
from PIL import Image
from PySide6.QtWidgets import QApplication
from PySide6.QtCore import QPoint
from rapid_collage.app import CollageWindow,STYLE
from rapid_collage.project import import_media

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
    w=CollageWindow(recover=False); w.recovery=tmp_path/'recovery.json'; w.append_tiles(import_media(paths)); w.resize(1400,650); w.show()
    try:
        wait(app,lambda:w.canvas.image is not None and len(w.project.layout)==3)
        first=w.project.tiles[0]; w.select(first.item.id); w.resize_selected(1.4)
        assert first.weight==1.4
        w.exclude.setChecked(True)
        wait(app,lambda:len(w.project.layout)==2)
        assert first.item.excluded
        w.undo(); assert not w.project.tiles[0].item.excluded
        assert w.strip.mapTo(w,QPoint(0,w.strip.height())).y()<=w.height()
    finally: w.close()
