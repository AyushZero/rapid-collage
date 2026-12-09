import copy
import io
import sys
import threading
import json
import hashlib
import tempfile
import uuid
import os
from dataclasses import asdict
from pathlib import Path
from PySide6.QtCore import Qt,QTimer,QThreadPool,QRectF,QSize,Signal,QEvent,QUrl
from PySide6.QtGui import QPainter,QPen,QColor,QImage,QPixmap,QIcon
from PySide6.QtWidgets import (QApplication,QMainWindow,QWidget,QVBoxLayout,QHBoxLayout,QFormLayout,
    QLabel,QFileDialog,QMessageBox,QComboBox,QCheckBox,QScrollArea,QSpinBox,QDoubleSpinBox,QLineEdit,
    QColorDialog,QListWidgetItem,QAbstractItemView,QAbstractSpinBox,QDialog,QDialogButtonBox,QSizePolicy,QProgressBar,QStackedWidget,QSlider)
from PySide6.QtMultimedia import QMediaPlayer,QAudioOutput
from PySide6.QtMultimediaWidgets import QVideoWidget
from .ui_common import STYLE,button,number
from .project_switch import preserve_and_reset,shortcut
from .project import CollageProject,PRESETS,import_media,import_rapid
from .model import PHOTOS,VIDEOS,discover
from .layout import generate,relative_sizes
from .render import render
from .workers import Task,qimage
from .media import read_photo,video_frame
from .widgets import Filmstrip
from .video_export import CollageExporter
from .export import Cancelled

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
            p.setPen(QColor('#aab7ca')); p.drawText(self.rect(),Qt.AlignmentFlag.AlignCenter,'Add media, adjust settings, then click Generate preview')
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
        self.render_cancel=None; self.closing=False; self.preview_directory=tempfile.TemporaryDirectory(prefix='rapid-collage-preview-')
        self.build_ui(); self.refresh(False)
        self.thumb_timer=QTimer(self); self.thumb_timer.setInterval(150); self.thumb_timer.timeout.connect(self.thumbnails); self.thumb_timer.start()
        QApplication.instance().installEventFilter(self)
        if path: self.open_path(path)
        elif recover and self.recovery.exists(): self.open_path(str(self.recovery),True)

    def build_ui(self):
        center=QWidget(); self.setCentralWidget(center); root=QVBoxLayout(center)
        top=QHBoxLayout(); title=QLabel('RAPID COLLAGE'); title.setObjectName('title'); top.addWidget(title)
        shortcut(self,self.new_project)
        for text,fn in [('New project',self.new_project),('Adjust images',self.adjust_images),('Add files',self.add_files),('Add folder',self.import_folder),('Import Rapid project',self.add_rapid),('Open',self.open_dialog),('Save',self.save_as)]: top.addWidget(button(text,fn))
        top.addStretch(); root.addLayout(top)
        self.topbar=QHBoxLayout(); self.generate_button=button('Generate preview',lambda:self.request_preview(False),True); self.topbar.addWidget(self.generate_button)
        self.preview_status=QLabel(); self.preview_status.setSizePolicy(QSizePolicy.Policy.Ignored,QSizePolicy.Policy.Preferred); self.topbar.addWidget(self.preview_status,1)
        self.preview_progress=QProgressBar(); self.preview_progress.setRange(0,0); self.preview_progress.setMaximumWidth(120); self.preview_progress.hide(); self.topbar.addWidget(self.preview_progress)
        self.topbar.addStretch(); self.topbar.addWidget(button('Export image',self.export_image,True)); root.addLayout(self.topbar)
        middle=QHBoxLayout(); self.canvas=CollageCanvas(); self.viewer=QStackedWidget(); self.viewer.addWidget(self.canvas); middle.addWidget(self.viewer,1)
        self.video_widget=QVideoWidget(); self.viewer.addWidget(self.video_widget)
        self.player=QMediaPlayer(self); self.audio=QAudioOutput(self); self.player.setAudioOutput(self.audio); self.player.setVideoOutput(self.video_widget)
        self.player.errorOccurred.connect(lambda _,message:self.statusBar().showMessage(message,15000))
        self.canvas.selected.connect(self.select); self.canvas.begin.connect(self.begin_gesture); self.canvas.pan.connect(self.pan); self.canvas.end.connect(self.end_gesture)
        sidebar=QWidget(); form=QFormLayout(sidebar)
        rotation_row=QHBoxLayout()
        self.rotate_left=button('↶ Anticlockwise',lambda:self.rotate_selected(-90)); self.rotate_right=button('↷ Clockwise',lambda:self.rotate_selected(90))
        rotation_row.addWidget(self.rotate_left); rotation_row.addWidget(self.rotate_right); form.addRow(rotation_row)
        self.preset=QComboBox(); self.preset.addItems([*PRESETS,'Custom']); self.preset.currentTextChanged.connect(self.preset_changed); form.addRow('Canvas',self.preset)
        self.width_box=QSpinBox(); self.height_box=QSpinBox()
        for box in (self.width_box,self.height_box): box.setRange(2,8192); box.setKeyboardTracking(False); box.valueChanged.connect(self.size_changed)
        form.addRow('Width (px)',self.width_box); form.addRow('Height (px)',self.height_box)
        self.limit_sizes=QCheckBox('Limit tile size variation'); self.limit_sizes.toggled.connect(lambda value:self.change(lambda:setattr(self.project,'limit_tile_sizes',value)))
        form.addRow(self.limit_sizes)
        self.min_size=number(10,100,5,0); self.max_size=number(100,1000,10,0)
        self.min_size.setSuffix('%'); self.max_size.setSuffix('%')
        self.min_size.valueChanged.connect(lambda value:self.change(lambda:setattr(self.project,'min_tile_percent',value)))
        self.max_size.valueChanged.connect(lambda value:self.change(lambda:setattr(self.project,'max_tile_percent',value)))
        form.addRow('Smallest tile',self.min_size); form.addRow('Biggest tile',self.max_size)
        size_help=QLabel('100% = average tile area. Try 80%–120% for similar sizes. Tighter limits may leave more background.'); size_help.setWordWrap(True); form.addRow(size_help)
        self.size_range=QLabel(); self.size_range.setWordWrap(True); form.addRow(self.size_range)
        form.addRow(button('Shuffle layout on next generation',self.regenerate))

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
        form.addRow(QLabel('VIDEO COMPOSITION'))
        self.duration_mode=QComboBox(); self.duration_mode.addItems(['shortest','longest','custom']); self.duration_mode.currentTextChanged.connect(lambda v:self.change(lambda:setattr(self.project,'duration_mode',v),False)); form.addRow('Duration',self.duration_mode)
        self.custom_duration=number(.04,86400,.1,3); self.custom_duration.valueChanged.connect(lambda v:self.change(lambda:setattr(self.project,'custom_duration',v),False)); form.addRow('Custom seconds',self.custom_duration)
        self.source_in=number(0,86400,.01,3); self.source_out=number(0,86400,.01,3)
        self.source_in.valueChanged.connect(self.trim_changed); self.source_out.valueChanged.connect(self.trim_changed)
        form.addRow('Selected video in',self.source_in); form.addRow('Selected video out',self.source_out)
        self.end_mode=QComboBox(); self.end_mode.addItems(['loop','hold']); self.end_mode.currentTextChanged.connect(lambda v:self.tiles_change(lambda t:setattr(t,'end_mode',v),False)); form.addRow('Short clip ending',self.end_mode)
        self.audio_mode=QComboBox(); self.audio_mode.addItems(['silence','music','clip']); self.audio_mode.currentTextChanged.connect(lambda v:self.change(lambda:setattr(self.project,'audio_mode',v),False)); form.addRow('Soundtrack',self.audio_mode)
        self.audio_source=QComboBox(); self.audio_source.currentIndexChanged.connect(lambda:self.change(lambda:setattr(self.project,'audio_source',self.audio_source.currentData() or ''),False)); form.addRow('Clip audio',self.audio_source)
        form.addRow(button('Choose music',self.choose_music))
        self.fps=QComboBox(); self.fps.addItems(['24','25','30','60']); self.fps.currentTextChanged.connect(lambda v:self.change(lambda:setattr(self.project,'fps',int(v)),False)); form.addRow('FPS',self.fps)
        self.topbar.addWidget(button('Play video preview',self.video_preview)); self.topbar.addWidget(button('Edit layout',self.edit_layout)); self.topbar.addWidget(button('Export MP4',self.export_video))
        scroll=QScrollArea(); scroll.setWidgetResizable(True); scroll.setWidget(sidebar); scroll.setFixedWidth(300); middle.addWidget(scroll)
        root.addLayout(middle,1)
        self.strip=Filmstrip(); self.strip.setSelectionMode(QAbstractItemView.SelectionMode.ExtendedSelection); self.strip.setIconSize(QSize(96,68))
        self.strip.itemSelectionChanged.connect(self.strip_selected); self.strip.reordered.connect(self.reordered); root.addWidget(self.strip)
        self.video_controls=QWidget(); vr=QHBoxLayout(self.video_controls)
        vr.addWidget(button('Play / pause',lambda:self.player.pause() if self.player.playbackState()==QMediaPlayer.PlaybackState.PlayingState else self.player.play()))
        self.seekbar=QSlider(Qt.Orientation.Horizontal); self.seekbar.setRange(0,1000); self.seekbar.sliderMoved.connect(lambda v:self.player.setPosition(round(v/1000*self.player.duration()))); vr.addWidget(self.seekbar,1)
        self.player.positionChanged.connect(lambda p:self.seekbar.setValue(round(p/max(1,self.player.duration())*1000)) if not self.seekbar.isSliderDown() else None)
        root.addWidget(self.video_controls); self.video_controls.hide()
        footer=QHBoxLayout(); self.status=QLabel(); self.status.setSizePolicy(QSizePolicy.Policy.Ignored,QSizePolicy.Policy.Preferred); footer.addWidget(self.status,1)
        self.progress=QProgressBar(); self.progress.setMaximumWidth(230); footer.addWidget(self.progress); self.progress.hide()
        self.cancel_button=button('Cancel render',lambda:self.render_cancel.set() if self.render_cancel else None); footer.addWidget(self.cancel_button); self.cancel_button.hide()
        root.addLayout(footer); self.root_layout=root

    def background(self,fn,done,pool=None,error=None):
        task=Task(fn); self.jobs.add(task); task.signals.result.connect(done); task.signals.error.connect(error or self.error)
        task.signals.done.connect(lambda:self.jobs.discard(task)); (pool or self.pool).start(task)
    def error(self,message): QMessageBox.warning(self,'Rapid Collage',str(message))
    def change(self,fn,layout=True):
        if self.syncing: return
        before=copy.deepcopy(self.project); fn()
        if self.project!=before:
            self.edit_layout()
            self.history.append(before); self.history=self.history[-60:]; self.future=[]; self.refresh(layout); self.save_timer.start()
    def tiles_change(self,fn,layout=True):
        self.change(lambda:[fn(t) for t in self.project.tiles if t.item.id in self.selection],layout)
    def resize_selected(self,factor): self.tiles_change(lambda t:setattr(t,'weight',max(.1,min(10,t.weight*factor))))
    def rotate_selected(self,degrees): self.tiles_change(lambda t:t.rotate(degrees))
    def adjust_images(self):
        if not any(t.item.is_photo for t in self.project.tiles):
            self.statusBar().showMessage('Add photos first to use quick adjustment.',8000); return
        from .adjustment import AdjustmentDialog
        self.edit_layout(); dialog=AdjustmentDialog(self); dialog.exec(); dialog.deleteLater()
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
        self.rotate_left.setEnabled(tile is not None); self.rotate_right.setEnabled(tile is not None)
        self.width_box.setValue(p.width); self.height_box.setValue(p.height)
        self.preset.setCurrentText(next((key for key,value in PRESETS.items() if value==(p.width,p.height)),'Custom'))
        self.transparent.setChecked(p.transparent)
        self.limit_sizes.setChecked(p.limit_tile_sizes); self.min_size.setValue(p.min_tile_percent); self.max_size.setValue(p.max_tile_percent)
        self.min_size.setEnabled(p.limit_tile_sizes); self.max_size.setEnabled(p.limit_tile_sizes)
        self.exclude.setChecked(bool(tile and tile.item.excluded)); self.crop.setChecked(bool(tile and tile.crop)); self.zoom.setValue(tile.zoom if tile else 1)
        self.duration_mode.setCurrentText(p.duration_mode); self.custom_duration.setValue(p.custom_duration); self.audio_mode.setCurrentText(p.audio_mode); self.fps.setCurrentText(str(p.fps))
        self.source_in.setValue(tile.item.trim_start if tile else 0); self.source_out.setValue((tile.item.trim_end if tile.item.trim_end is not None else tile.item.duration) if tile else 0)
        for control in (self.source_in,self.source_out,self.end_mode): control.setEnabled(bool(tile and not tile.item.is_photo))
        if tile: self.end_mode.setCurrentText(tile.end_mode)
        self.audio_source.clear()
        for t in p.included():
            if not t.item.is_photo: self.audio_source.addItem(Path(t.item.path).name,t.item.id)
        self.audio_source.setCurrentIndex(self.audio_source.findData(p.audio_source))
        self.canvas.selection=set(self.selection); self.canvas.update(); self.syncing=False
    def refresh(self,layout=True):
        self.strip.blockSignals(True); self.strip.clear()
        for n,tile in enumerate(self.project.tiles):
            entry=QListWidgetItem(f'{n+1:03d} '+('× ' if tile.item.excluded else '')+Path(tile.item.path).name[:14]); entry.setSizeHint(QSize(116,98)); entry.setData(Qt.ItemDataRole.UserRole,tile.item.id)
            entry.setToolTip(tile.item.path); self.strip.addItem(entry); entry.setSelected(tile.item.id in self.selection)
            if tile.item.id in self.icons: entry.setIcon(self.icons[tile.item.id])
        self.strip.blockSignals(False); self.refresh_controls(); self.invalidate_preview(layout)
    def invalidate_preview(self,layout=True):
        self.generation+=1
        if self.preview_cancel: self.preview_cancel.set()
        self.preview_pool.clear(); self.preview_cancel=None
        if layout: self.project.layout={}
        self.preview_progress.hide(); self.generate_button.setEnabled(bool(self.project.included()))
        self.preview_status.setText('Changes pending — generate preview' if self.project.included() else 'Add media to begin')
        self.size_range.clear()
        # Keep the previous rendered composition and its hit-test geometry together.
        self.canvas.update()

    def request_preview(self,layout=True):
        if not self.project.included(): return
        self.edit_layout()
        self.generate_button.setEnabled(False); self.preview_progress.show(); self.preview_status.setText('Generating…')
        self.generation+=1; generation=self.generation
        if self.preview_cancel: self.preview_cancel.set()
        self.preview_pool.clear(); cancel=threading.Event(); self.preview_cancel=cancel
        # Exports requested before this worker finishes must regenerate the new layout too.
        if layout: self.project.layout={}
        snapshot=copy.deepcopy(self.project)
        def work():
            if layout or not snapshot.layout: snapshot.layout=generate(snapshot,cancel)
            if cancel.is_set(): return None
            scale=min(1,1100/snapshot.width,700/snapshot.height); errors=[]
            image=render(snapshot,max(1,round(snapshot.width*scale)),max(1,round(snapshot.height*scale)),preview=True,errors=errors,cancel=cancel)
            return snapshot.layout,qimage(image),errors
        def done(result):
            if result is None or generation!=self.generation: return
            self.preview_cancel=None; self.preview_progress.hide(); self.generate_button.setEnabled(True)
            self.preview_status.setText('Preview ready' if not result[2] else 'Preview ready with errors')
            self.project.layout,image,errors=result; self.canvas.project=copy.deepcopy(self.project); self.canvas.image=image; self.canvas.update()
            smallest,biggest=relative_sizes(self.project.layout)
            self.size_range.setText(f'Current range: {smallest:.0f}%–{biggest:.0f}% of average' if self.project.layout else '')
            coverage=sum(r[2]*r[3] for r in self.project.layout.values())*100
            self.status.setText(f'{len(self.project.included())} included / {len(self.project.tiles)} total • {coverage:.1f}% tile coverage • '+(f'{len(errors)} preview errors (see status)' if errors else 'saved automatically'))
            if errors: self.statusBar().showMessage(' | '.join(errors),20000)
            self.save_timer.start()
        def failed(message):
            if generation!=self.generation: return
            self.preview_cancel=None; self.preview_progress.hide(); self.generate_button.setEnabled(True); self.preview_status.setText('Generation failed — try again'); self.error(message)
        self.background(work,done,self.preview_pool,error=failed)
    def begin_gesture(self): self.gesture=copy.deepcopy(self.project)
    def pan(self,key,x,y):
        tile=next(t for t in self.project.tiles if t.item.id==key); tile.pan_x=x; tile.pan_y=y; self.invalidate_preview(False)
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
        epoch=self.epoch
        if path: self.background(lambda:import_rapid(path),lambda tiles:self.append_tiles(tiles) if epoch==self.epoch else None)
    def new_project(self):
        if self.render_cancel:
            self.statusBar().showMessage('Finish or cancel rendering before starting a new project.',10000); return
        def reset():
            self.epoch+=1; self.edit_layout(); self.player.setSource(QUrl()); self.project=CollageProject(); self.path=None
            self.selection=set(); self.history=[]; self.future=[]; self.gesture=None; self.icons.clear(); self.pending.clear()
            self.canvas.image=None; self.canvas.project=None; self.refresh(False); self.save()
        preserve_and_reset(self,self.project,self.path,self.recovery,bool(self.project.tiles),'.collage.json',reset,self.error)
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
        self.epoch+=1; self.project=project; self.path=None if recovery else path; self.selection=set(); self.history=[]; self.future=[]; self.icons.clear(); self.pending.clear(); self.canvas.image=None; self.canvas.project=None; self.refresh(False)
        self.request_preview(False)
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
        if self.render_cancel: return
        if not self.project.included(): return
        path,kind=QFileDialog.getSaveFileName(self,'Export collage','collage.png','PNG (*.png);;JPEG (*.jpg)',options=QFileDialog.Option.DontConfirmOverwrite)
        if not path: return
        if not Path(path).suffix: path+='.jpg' if kind.startswith('JPEG') else '.png'
        if Path(path).exists(): self.error('Choose a new output filename.'); return
        snapshot=copy.deepcopy(self.project)
        def export(cancel,progress):
            if not snapshot.layout: snapshot.layout=generate(snapshot,cancel)
            image=render(snapshot,cancel=cancel)
            if cancel.is_set(): raise Cancelled()
            target=Path(path).resolve(); temp=target.with_name('.rapid-'+uuid.uuid4().hex+target.suffix)
            try:
                if target.suffix.lower()=='.png': image.save(temp,format='PNG')
                else: image.convert('RGB').save(temp,format='JPEG',quality=95)
                if cancel.is_set(): raise Cancelled()
                os.rename(temp,target)
            finally: temp.unlink(missing_ok=True)
            return path
        self.start_render(export,lambda p:self.statusBar().showMessage('Export complete: '+p,20000),'Rendering image…')
    def trim_changed(self):
        if self.syncing: return
        tile=self.selected_tile()
        if tile and not tile.item.is_photo: self.change(lambda:tile.item.set_trim(self.source_in.value(),self.source_out.value()),False)
    def choose_music(self):
        path,_=QFileDialog.getOpenFileName(self,'Music','','Audio (*.mp3 *.wav *.m4a *.flac *.ogg);;All files (*)')
        if path: self.change(lambda:setattr(self.project,'music',path),False)
    def start_render(self,fn,done,label):
        if self.render_cancel: return
        self.render_cancel=threading.Event(); cancel=self.render_cancel; self.progress.setRange(0,0); self.progress.show(); self.cancel_button.show(); self.statusBar().showMessage(label)
        task=Task(lambda:None)
        def work():
            try: return True,fn(cancel,task.signals.progress.emit)
            except Cancelled: return False,None
        def finished(result):
            self.render_cancel=None
            if self.closing: return
            self.progress.hide(); self.cancel_button.hide()
            if result[0]: done(result[1])
            else: self.statusBar().showMessage('Render cancelled',10000)
        def failed(error): finished((False,None)); self.error(error) if not self.closing else None
        task.fn=work; self.jobs.add(task); task.signals.result.connect(finished); task.signals.error.connect(failed)
        task.signals.progress.connect(self.render_progress); task.signals.done.connect(lambda:self.jobs.discard(task)); self.pool.start(task)
    def render_progress(self,n,total,name,eta):
        self.progress.setRange(0,total); self.progress.setValue(n); self.statusBar().showMessage(f'{n}/{total} • {name} • ~{eta:.0f}s remaining')
    def edit_layout(self): self.player.pause(); self.viewer.setCurrentWidget(self.canvas); self.video_controls.hide()
    def signature(self): return hashlib.sha256(json.dumps(asdict(self.project),sort_keys=True).encode()).hexdigest()
    def video_preview(self):
        if self.render_cancel or not self.project.included(): return
        signature=self.signature(); target=Path(self.preview_directory.name)/(signature+'.mp4')
        def play(path):
            if signature!=self.signature(): self.statusBar().showMessage('Layout changed; request a new preview.',10000); return
            self.viewer.setCurrentWidget(self.video_widget); self.video_controls.show(); self.player.setSource(QUrl.fromLocalFile(str(path))); self.player.play()
        if target.exists(): play(target); return
        snapshot=copy.deepcopy(self.project); scale=min(1,720/snapshot.width,540/snapshot.height)
        width=max(2,round(snapshot.width*scale/2)*2); height=max(2,round(snapshot.height*scale/2)*2)
        self.start_render(lambda cancel,progress:CollageExporter(snapshot,cancel,progress).render_video(target,width,height),play,'Building synchronized preview…')
    def export_video(self):
        if self.render_cancel or not self.project.included(): return
        path,_=QFileDialog.getSaveFileName(self,'Export video collage','collage.mp4','MP4 (*.mp4)',options=QFileDialog.Option.DontConfirmOverwrite)
        if not path: return
        if not path.lower().endswith('.mp4'): path+='.mp4'
        snapshot=copy.deepcopy(self.project)
        self.start_render(lambda cancel,progress:CollageExporter(snapshot,cancel,progress).render_video(path),lambda p:self.statusBar().showMessage('Export complete: '+p,20000),'Exporting video collage…')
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
        self.closing=True; self.player.stop(); self.player.setSource(QUrl())
        if self.render_cancel: self.render_cancel.set()
        self.thumb_timer.stop(); self.save()
        if self.preview_cancel: self.preview_cancel.set()
        self.preview_pool.clear(); self.preview_pool.waitForDone(); self.pool.clear(); self.pool.waitForDone(); self.save_pool.waitForDone()
        QApplication.instance().removeEventFilter(self); event.accept()
        self.preview_directory.cleanup()

def main():
    app=QApplication(sys.argv); app.setApplicationName('RapidCollage'); app.setStyle('Fusion'); app.setStyleSheet(STYLE)
    window=CollageWindow(sys.argv[1] if len(sys.argv)>1 else None); window.show(); sys.exit(app.exec())
