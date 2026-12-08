import copy
import io
import sys
import threading
from pathlib import Path
from PySide6.QtCore import Qt,QTimer,QThreadPool,QRectF,QSize,Signal,QEvent,QUrl
from PySide6.QtGui import QPainter,QPen,QColor,QImage,QPixmap,QIcon
from PySide6.QtWidgets import (QApplication,QMainWindow,QWidget,QVBoxLayout,QHBoxLayout,QFormLayout,
    QLabel,QFileDialog,QMessageBox,QComboBox,QCheckBox,QScrollArea,QSpinBox,QDoubleSpinBox,QLineEdit,
    QColorDialog,QListWidgetItem,QAbstractItemView,QAbstractSpinBox,QDialog,QDialogButtonBox,QSizePolicy)
from .ui_common import STYLE,button,number
from .project import CollageProject,PRESETS,import_media,import_rapid
from .model import PHOTOS,VIDEOS,discover
from .layout import generate
from .render import render
from .workers import Task,qimage
from .media import read_photo,video_frame
from .widgets import Filmstrip

class CollageCanvas(QWidget):
    selected=Signal(str,bool)
    begin=Signal()
    pan=Signal(str,float,float)
    end=Signal()
    def __init__(self):
        super().__init__(); self.setMinimumSize(160,120); self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.project=None; self.image=None; self.selection=set(); self.drag=None
    def canvas_rect(self):
        if not self.project: return QRectF(self.rect())
        scale=min((self.width()-24)/self.project.width,(self.height()-24)/self.project.height)
        w,h=self.project.width*scale,self.project.height*scale
        return QRectF((self.width()-w)/2,(self.height()-h)/2,w,h)
    def tile_rect(self,rect):
        c=self.canvas_rect(); x,y,w,h=rect
        return QRectF(c.x()+x*c.width(),c.y()+y*c.height(),w*c.width(),h*c.height())
    def paintEvent(self,event):
        p=QPainter(self); p.fillRect(self.rect(),QColor('#101319')); c=self.canvas_rect()
        if self.image is not None:
            p.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform); p.drawImage(c,self.image)
        else:
            p.setPen(QColor('#aab7ca')); p.drawText(self.rect(),Qt.AlignmentFlag.AlignCenter,'Import images or videos to build a collage')
        if self.project:
            p.setPen(QPen(QColor('#70bcff'),2))
            for identity in self.selection:
                if identity in self.project.layout: p.drawRect(self.tile_rect(self.project.layout[identity]))
    def mousePressEvent(self,event):
        if not self.project: return
        self.setFocus()
        for tile in reversed(self.project.included()):
            rect=self.project.layout.get(tile.item.id)
            if rect and self.tile_rect(rect).contains(event.position()):
                self.selected.emit(tile.item.id,bool(event.modifiers()&Qt.KeyboardModifier.ControlModifier))
                if tile.crop:
                    self.begin.emit(); self.drag=(tile.item.id,event.position(),tile.pan_x,tile.pan_y,self.tile_rect(rect))
                break
    def mouseMoveEvent(self,event):
        if self.drag:
            key,start,x,y,rect=self.drag; delta=event.position()-start
            self.pan.emit(key,max(-2,min(2,x+delta.x()/max(1,rect.width()))),max(-2,min(2,y+delta.y()/max(1,rect.height()))))
    def mouseReleaseEvent(self,event):
        if self.drag: self.drag=None; self.end.emit()

class CollageWindow(QMainWindow):
    def __init__(self,path=None,recover=True):
        super().__init__(); self.setWindowTitle('Rapid Collage • Photos & Video'); self.resize(1400,850)
        self.project=CollageProject(); self.path=None; self.recovery=Path(__file__).resolve().parent.parent/'.state/recovery.collage.json'
        self.selection=set(); self.history=[]; self.future=[]; self.gesture=None; self.syncing=False; self.jobs=set(); self.generation=0; self.preview_cancel=None
        self.pool=QThreadPool(self); self.pool.setMaxThreadCount(2); self.preview_pool=QThreadPool(self); self.preview_pool.setMaxThreadCount(1)
        self.save_pool=QThreadPool(self); self.save_pool.setMaxThreadCount(1); self.icons={}; self.pending=set(); self.epoch=0
        self.save_timer=QTimer(self); self.save_timer.setSingleShot(True); self.save_timer.setInterval(400); self.save_timer.timeout.connect(self.save)
        self.build_ui(); self.refresh(False)
        self.thumb_timer=QTimer(self); self.thumb_timer.setInterval(150); self.thumb_timer.timeout.connect(self.thumbnails); self.thumb_timer.start()
        QApplication.instance().installEventFilter(self)
        if path: self.open_path(path)
        elif recover and self.recovery.exists(): self.open_path(str(self.recovery),True)

    def build_ui(self):
        center=QWidget(); self.setCentralWidget(center); root=QVBoxLayout(center)
        top=QHBoxLayout(); title=QLabel('RAPID COLLAGE'); title.setObjectName('title'); top.addWidget(title)
        for text,fn in [('Add files',self.add_files),('Import folder',self.import_folder),('Import Rapid project',self.add_rapid),('Open',self.open_dialog),('Save',self.save_as)]: top.addWidget(button(text,fn))
        top.addStretch(); top.addWidget(button('Export image',self.export_image,True)); root.addLayout(top); self.topbar=top
        middle=QHBoxLayout(); self.canvas=CollageCanvas(); middle.addWidget(self.canvas,1)
        self.canvas.selected.connect(self.select); self.canvas.begin.connect(self.begin_gesture); self.canvas.pan.connect(self.pan); self.canvas.end.connect(self.end_gesture)
        sidebar=QWidget(); form=QFormLayout(sidebar)
        self.preset=QComboBox(); self.preset.addItems([*PRESETS,'Custom']); self.preset.currentTextChanged.connect(self.preset_changed); form.addRow('Canvas',self.preset)
        self.width_box=QSpinBox(); self.height_box=QSpinBox()
        for box in (self.width_box,self.height_box): box.setRange(2,8192); box.setKeyboardTracking(False); box.valueChanged.connect(self.size_changed)
        form.addRow('Width (px)',self.width_box); form.addRow('Height (px)',self.height_box)
        form.addRow(button('Regenerate layout',self.regenerate))
        form.addRow(button('Make selected larger',lambda:self.resize_selected(1.4)))
        form.addRow(button('Make selected smaller',lambda:self.resize_selected(1/1.4)))
        self.exclude=QCheckBox('Exclude selected'); self.exclude.toggled.connect(lambda value:self.tiles_change(lambda t:setattr(t.item,'excluded',value))); form.addRow(self.exclude)
        self.crop=QCheckBox('Crop selected to fill tile'); self.crop.toggled.connect(lambda value:self.tiles_change(lambda t:setattr(t,'crop',value),False)); form.addRow(self.crop)
        form.addRow(button('Crop all to fill the canvas',self.crop_all))
        self.zoom=number(1,8,.1); self.zoom.valueChanged.connect(lambda value:self.tiles_change(lambda t:setattr(t,'zoom',value),False)); form.addRow('Crop zoom',self.zoom)
        form.addRow(button('Reset selected crop',self.reset_crop))
        form.addRow(button('Background color',self.choose_color)); form.addRow(button('Background image',self.choose_background))
        form.addRow(button('Clear background image',lambda:self.change(lambda:setattr(self.project,'background_image',''),False)))
        self.transparent=QCheckBox('Transparent background (PNG)'); self.transparent.toggled.connect(lambda v:self.change(lambda:setattr(self.project,'transparent',v),False)); form.addRow(self.transparent)
        help_label=QLabel('Ctrl-click to select multiple tiles.\nDrag a cropped tile to reposition.\nUse the filmstrip to exclude or reorder.\n\nNo automatic cropping. Remaining space uses the selected background.')
        help_label.setWordWrap(True); form.addRow(help_label)
        self.form=form
        scroll=QScrollArea(); scroll.setWidgetResizable(True); scroll.setWidget(sidebar); scroll.setFixedWidth(300); middle.addWidget(scroll)
        root.addLayout(middle,1)
        self.strip=Filmstrip(); self.strip.setSelectionMode(QAbstractItemView.SelectionMode.ExtendedSelection); self.strip.setIconSize(QSize(96,68))
        self.strip.itemSelectionChanged.connect(self.strip_selected); self.strip.reordered.connect(self.reordered); root.addWidget(self.strip)
        self.status=QLabel(); root.addWidget(self.status); self.root_layout=root

    def background(self,fn,done,pool=None,error=None):
        task=Task(fn); self.jobs.add(task); task.signals.result.connect(done); task.signals.error.connect(error or self.error)
        task.signals.done.connect(lambda:self.jobs.discard(task)); (pool or self.pool).start(task)
    def error(self,message): QMessageBox.warning(self,'Rapid Collage',str(message))
    def change(self,fn,layout=True):
        if self.syncing: return
        before=copy.deepcopy(self.project); fn()
        if self.project!=before:
            self.history.append(before); self.history=self.history[-60:]; self.future=[]; self.refresh(layout); self.save_timer.start()
    def tiles_change(self,fn,layout=True):
        self.change(lambda:[fn(t) for t in self.project.tiles if t.item.id in self.selection],layout)
    def resize_selected(self,factor): self.tiles_change(lambda t:setattr(t,'weight',max(.1,min(10,t.weight*factor))))
    def regenerate(self): self.change(lambda:setattr(self.project,'seed',self.project.seed+1))
    def preset_changed(self,text):
        if text in PRESETS:
            def update(): self.project.width,self.project.height=PRESETS[text]
            self.change(update)
    def size_changed(self):
        if self.syncing: return
        def update(): self.project.width,self.project.height=self.width_box.value(),self.height_box.value()
        self.change(update)
    def select(self,key,multi=False):
        if multi:
            if key in self.selection: self.selection.remove(key)
            else: self.selection.add(key)
        else: self.selection={key}
        self.refresh_controls()
        self.strip.blockSignals(True)
        for n in range(self.strip.count()): self.strip.item(n).setSelected(self.strip.item(n).data(Qt.ItemDataRole.UserRole) in self.selection)
        self.strip.blockSignals(False)
    def strip_selected(self):
        self.selection={entry.data(Qt.ItemDataRole.UserRole) for entry in self.strip.selectedItems()}; self.refresh_controls()
    def selected_tile(self): return next((t for t in self.project.tiles if t.item.id in self.selection),None)
    def refresh_controls(self):
        self.syncing=True; p=self.project; tile=self.selected_tile()
        self.width_box.setValue(p.width); self.height_box.setValue(p.height)
        self.preset.setCurrentText(next((key for key,value in PRESETS.items() if value==(p.width,p.height)),'Custom'))
        self.transparent.setChecked(p.transparent)
        self.exclude.setChecked(bool(tile and tile.item.excluded)); self.crop.setChecked(bool(tile and tile.crop)); self.zoom.setValue(tile.zoom if tile else 1)
        self.canvas.selection=set(self.selection); self.canvas.update(); self.syncing=False
    def refresh(self,layout=True):
        self.canvas.project=self.project
        self.strip.blockSignals(True); self.strip.clear()
        for n,tile in enumerate(self.project.tiles):
            entry=QListWidgetItem(f'{n+1:03d} '+('× ' if tile.item.excluded else '')+Path(tile.item.path).name[:14]); entry.setSizeHint(QSize(116,98)); entry.setData(Qt.ItemDataRole.UserRole,tile.item.id)
            entry.setToolTip(tile.item.path); self.strip.addItem(entry); entry.setSelected(tile.item.id in self.selection)
            if tile.item.id in self.icons: entry.setIcon(self.icons[tile.item.id])
        self.strip.blockSignals(False); self.refresh_controls(); self.request_preview(layout)
    def request_preview(self,layout=True):
        self.generation+=1; generation=self.generation
        if self.preview_cancel: self.preview_cancel.set()
        self.preview_pool.clear(); cancel=threading.Event(); self.preview_cancel=cancel
        snapshot=copy.deepcopy(self.project)
        def work():
            if layout or not snapshot.layout: snapshot.layout=generate(snapshot,cancel)
            if cancel.is_set(): return None
            scale=min(1,1100/snapshot.width,700/snapshot.height); errors=[]
            image=render(snapshot,max(1,round(snapshot.width*scale)),max(1,round(snapshot.height*scale)),preview=True,errors=errors,cancel=cancel)
            return snapshot.layout,qimage(image),errors
        def done(result):
            if result is None or generation!=self.generation: return
            self.project.layout,image,errors=result; self.canvas.project=self.project; self.canvas.image=image; self.canvas.update()
            coverage=sum(r[2]*r[3] for r in self.project.layout.values())*100
            self.status.setText(f'{len(self.project.included())} included / {len(self.project.tiles)} total • {coverage:.1f}% tile coverage • '+(f'{len(errors)} preview errors (see status)' if errors else 'saved automatically'))
            if errors: self.statusBar().showMessage(' | '.join(errors),20000)
            self.save_timer.start()
        self.background(work,done,self.preview_pool)
    def begin_gesture(self): self.gesture=copy.deepcopy(self.project)
    def pan(self,key,x,y):
        tile=next(t for t in self.project.tiles if t.item.id==key); tile.pan_x=x; tile.pan_y=y; self.request_preview(False)
    def end_gesture(self):
        if self.gesture and self.gesture!=self.project: self.history.append(self.gesture); self.future=[]; self.save_timer.start()
        self.gesture=None
    def crop_all(self):
        def update():
            layout=self.project.layout
            if not layout: return
            x=min(r[0] for r in layout.values()); y=min(r[1] for r in layout.values())
            width=max(r[0]+r[2] for r in layout.values())-x; height=max(r[1]+r[3] for r in layout.values())-y
            for key,r in layout.items(): layout[key]=[(r[0]-x)/width,(r[1]-y)/height,r[2]/width,r[3]/height]
            for tile in self.project.included(): tile.crop=True
        self.change(update,False)
    def reset_crop(self):
        def reset(tile): tile.crop=False; tile.pan_x=tile.pan_y=0; tile.zoom=1
        self.tiles_change(reset)
    def choose_color(self):
        color=QColorDialog.getColor(QColor(self.project.background),self)
        if color.isValid(): self.change(lambda:setattr(self.project,'background',color.name()),False)
    def choose_background(self):
        path,_=QFileDialog.getOpenFileName(self,'Background image','','Images (*.jpg *.jpeg *.png *.webp *.heic)')
        if path: self.change(lambda:setattr(self.project,'background_image',path),False)
    def reordered(self):
        ids=[self.strip.item(n).data(Qt.ItemDataRole.UserRole) for n in range(self.strip.count())]; mapping={t.item.id:t for t in self.project.tiles}
        if set(ids)==set(mapping) and len(ids)==len(mapping): self.change(lambda:setattr(self.project,'tiles',[mapping[key] for key in ids]))

    def append_tiles(self,tiles):
        self.change(lambda:self.project.tiles.extend(tiles))
        if tiles: self.select(tiles[0].item.id)
    def add_files(self):
        patterns=' '.join('*'+ext for ext in sorted(PHOTOS|VIDEOS)); paths,_=QFileDialog.getOpenFileNames(self,'Add media','',f'Media ({patterns})')
        if paths:
            existing=copy.deepcopy(self.project.tiles); epoch=self.epoch
            self.background(lambda:import_media(paths,existing),lambda tiles:self.append_tiles(tiles) if epoch==self.epoch else None)
    def import_folder(self):
        folder=QFileDialog.getExistingDirectory(self,'Import folder')
        if folder:
            existing=copy.deepcopy(self.project.tiles); epoch=self.epoch
            self.background(lambda:import_media([i.path for i in discover(folder)],existing),lambda tiles:self.append_tiles(tiles) if epoch==self.epoch else None)
    def add_rapid(self):
        path,_=QFileDialog.getOpenFileName(self,'Import Rapid Batch project','','Rapid projects (*.json)')
        if path: self.background(lambda:import_rapid(path),self.append_tiles)
    def save(self):
        self.save_timer.stop(); snapshot=copy.deepcopy(self.project); paths=[self.recovery]+([Path(self.path)] if self.path else [])
        self.background(lambda:[snapshot.save(p) for p in paths],lambda _:None,self.save_pool,error=lambda e:self.statusBar().showMessage('SAVE FAILED: '+e))
    def save_as(self):
        path,_=QFileDialog.getSaveFileName(self,'Save collage',self.path or 'collage.collage.json','Collage (*.collage.json)')
        if path:
            if not path.lower().endswith('.json'): path+='.collage.json'
            self.path=path; self.save()
    def open_dialog(self):
        path,_=QFileDialog.getOpenFileName(self,'Open collage','','Collage (*.json)')
        if path: self.open_path(path)
    def open_path(self,path,recovery=False):
        try: project=CollageProject.load(path)
        except Exception as exc: self.error(exc); return
        self.epoch+=1; self.project=project; self.path=None if recovery else path; self.selection=set(); self.history=[]; self.future=[]; self.icons.clear(); self.pending.clear(); self.refresh(False)
    def thumbnails(self):
        if len(self.pending)>=2: return
        viewport=self.strip.viewport().rect().adjusted(-150,0,150,0)
        for n,tile in enumerate(self.project.tiles):
            key=tile.item.id
            if key in self.icons or key in self.pending or not self.strip.visualItemRect(self.strip.item(n)).intersects(viewport): continue
            self.pending.add(key); epoch=self.epoch
            def load(item=tile.item): return qimage(read_photo(item.path,160)[0] if item.kind=='photo' else video_frame(item.path,item.frame_time if item.frame_time is not None else item.trim_start,160))
            self.background(load,lambda image,k=key,e=epoch:self.thumb_ready(k,e,image),error=lambda error,k=key,e=epoch:self.thumb_ready(k,e,None))
            if len(self.pending)>=2: break
    def thumb_ready(self,key,epoch,image):
        if epoch!=self.epoch: return
        self.pending.discard(key); self.icons[key]=QIcon(QPixmap.fromImage(image)) if image is not None else QIcon()
        for n in range(self.strip.count()):
            if self.strip.item(n).data(Qt.ItemDataRole.UserRole)==key: self.strip.item(n).setIcon(self.icons[key])
    def export_image(self):
        if not self.project.included(): return
        path,kind=QFileDialog.getSaveFileName(self,'Export collage','collage.png','PNG (*.png);;JPEG (*.jpg)',options=QFileDialog.Option.DontConfirmOverwrite)
        if not path: return
        if Path(path).exists(): self.error('Choose a new output filename.'); return
        snapshot=copy.deepcopy(self.project)
        def export():
            if not snapshot.layout: snapshot.layout=generate(snapshot)
            image=render(snapshot)
            image.save(path) if path.lower().endswith('.png') else image.convert('RGB').save(path,format='JPEG',quality=95)
            return path
        self.background(export,lambda p:self.statusBar().showMessage('Export complete: '+p,20000))
    def undo(self,redo=False):
        source,dest=(self.future,self.history) if redo else (self.history,self.future)
        if source: dest.append(copy.deepcopy(self.project)); self.project=source.pop(); self.refresh(False); self.save_timer.start()
    def eventFilter(self,watched,event):
        if event.type()!=QEvent.Type.KeyPress or QApplication.activeModalWidget() or not self.isActiveWindow(): return super().eventFilter(watched,event)
        if isinstance(QApplication.focusWidget(),(QLineEdit,QComboBox,QAbstractSpinBox)): return super().eventFilter(watched,event)
        if event.modifiers()&Qt.KeyboardModifier.ControlModifier:
            if event.key()==Qt.Key.Key_Z: self.undo(bool(event.modifiers()&Qt.KeyboardModifier.ShiftModifier)); return True
            if event.key()==Qt.Key.Key_S: self.save() if self.path else self.save_as(); return True
        if event.key()==Qt.Key.Key_X: self.tiles_change(lambda t:setattr(t.item,'excluded',not t.item.excluded)); return True
        return super().eventFilter(watched,event)
    def closeEvent(self,event):
        self.thumb_timer.stop(); self.save()
        if self.preview_cancel: self.preview_cancel.set()
        self.preview_pool.clear(); self.preview_pool.waitForDone(); self.pool.clear(); self.pool.waitForDone(); self.save_pool.waitForDone()
        QApplication.instance().removeEventFilter(self); event.accept()

def main():
    app=QApplication(sys.argv); app.setApplicationName('RapidCollage'); app.setStyle('Fusion'); app.setStyleSheet(STYLE)
    window=CollageWindow(sys.argv[1] if len(sys.argv)>1 else None); window.show(); sys.exit(app.exec())
