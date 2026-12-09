"""Fast, non-destructive photo adjustment without rendering the whole collage."""
import copy
from collections import OrderedDict
from pathlib import Path
from PySide6.QtCore import Qt, QRectF, QPointF, Signal, QThreadPool
from PySide6.QtGui import QPainter, QColor, QPen, QTransform, QShortcut, QKeySequence
from PySide6.QtWidgets import QDialog, QWidget, QVBoxLayout, QHBoxLayout, QLabel, QSizePolicy
from .ui_common import button
from .workers import Task, qimage
from .render import source_image, crop_bounds


class CropView(QWidget):
    cropped = Signal(object)

    def __init__(self):
        super().__init__()
        self.setMinimumSize(180,120)
        self.setSizePolicy(QSizePolicy.Policy.Expanding,QSizePolicy.Policy.Expanding)
        self.setCursor(Qt.CursorShape.CrossCursor)
        self.image = None
        self.start = self.end = None
        self.message = 'Loading image…'

    def image_rect(self):
        if self.image is None: return QRectF()
        scale = min(max(1,self.width()-24)/self.image.width(),max(1,self.height()-24)/self.image.height())
        w,h = self.image.width()*scale,self.image.height()*scale
        return QRectF((self.width()-w)/2,(self.height()-h)/2,w,h)

    def paintEvent(self,event):
        painter = QPainter(self)
        painter.fillRect(self.rect(),QColor('#101319'))
        if self.image is None:
            painter.setPen(QColor('#dce7f4'))
            painter.drawText(self.rect().adjusted(20,20,-20,-20),Qt.AlignmentFlag.AlignCenter|Qt.TextFlag.TextWordWrap,self.message)
            return
        painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
        painter.drawImage(self.image_rect(),self.image)
        if self.start is not None:
            rect = QRectF(self.start,self.end).normalized()
            painter.fillRect(rect,QColor(65,160,240,45))
            painter.setPen(QPen(QColor('#70bcff'),2))
            painter.drawRect(rect)

    def bounded(self,pos):
        rect = self.image_rect()
        return QPointF(max(rect.left(),min(rect.right(),pos.x())),max(rect.top(),min(rect.bottom(),pos.y())))

    def mousePressEvent(self,event):
        if event.button()==Qt.MouseButton.LeftButton and self.image_rect().contains(event.position()):
            self.start = self.end = event.position()
            self.update()

    def mouseMoveEvent(self,event):
        if self.start is not None:
            self.end = self.bounded(event.position()); self.update()

    def mouseReleaseEvent(self,event):
        if event.button()!=Qt.MouseButton.LeftButton or self.start is None: return
        rect = QRectF(self.start,self.bounded(event.position())).normalized()
        image = self.image_rect()
        self.start = self.end = None; self.update()
        # Ignore accidental clicks and tiny drags; no confirmation or Apply step.
        if rect.width()<6 or rect.height()<6: return
        self.cropped.emit([(rect.x()-image.x())/image.width(),(rect.y()-image.y())/image.height(),
                           rect.width()/image.width(),rect.height()/image.height()])


class AdjustmentDialog(QDialog):
    def __init__(self,owner):
        super().__init__(owner)
        self.owner = owner
        self.setWindowTitle('Quick image adjustment • Drag to crop')
        self.resize(1100,760)
        self.ids = [t.item.id for t in owner.project.tiles if t.item.is_photo]
        selected = next((key for key in self.ids if key in owner.selection),self.ids[0])
        self.index = self.ids.index(selected)
        self.history = []
        self.cache = OrderedDict()
        self.pending = set(); self.jobs = set(); self.errors = {}; self.closed = False
        self.pool = QThreadPool(self); self.pool.setMaxThreadCount(1)
        root = QVBoxLayout(self)
        self.caption = QLabel(); self.caption.setSizePolicy(QSizePolicy.Policy.Ignored,QSizePolicy.Policy.Fixed); root.addWidget(self.caption)
        row = QHBoxLayout()
        self.previous = button('←',lambda:self.navigate(-1))
        self.next = button('→',lambda:self.navigate(1))
        self.previous.setToolTip('Previous image · Left arrow'); self.next.setToolTip('Next image · Right arrow')
        for control in (self.previous,self.next): control.setFixedWidth(48); control.setMinimumHeight(60)
        self.view = CropView(); self.view.cropped.connect(self.crop)
        row.addWidget(self.previous,0,Qt.AlignmentFlag.AlignVCenter); row.addWidget(self.view,1); row.addWidget(self.next,0,Qt.AlignmentFlag.AlignVCenter)
        root.addLayout(row,1)
        root.addWidget(QLabel('Drag a rectangle to crop immediately. Changes save automatically. ← / → browse images.'))
        controls = QHBoxLayout(); controls.addStretch()
        self.undo_button = button('Undo · Ctrl+Z',self.undo)
        undo_row=QHBoxLayout(); undo_row.addStretch(); undo_row.addWidget(self.undo_button); undo_row.addStretch(); root.addLayout(undo_row)
        self.rotate_left = button('↶ Anticlockwise',lambda:self.rotate(-90))
        self.rotate_right = button('↷ Clockwise',lambda:self.rotate(90))
        for control in (self.rotate_left,self.rotate_right): controls.addWidget(control)
        controls.addStretch(); controls.addWidget(button('Done',self.accept)); root.addLayout(controls)
        for key,fn in [('Left',lambda:self.navigate(-1)),('Right',lambda:self.navigate(1)),('Ctrl+Z',self.undo)]:
            shortcut = QShortcut(QKeySequence(key),self); shortcut.activated.connect(fn)
        self.show_image()

    def tile(self):
        key = self.ids[self.index]
        return next(t for t in self.owner.project.tiles if t.item.id==key)

    def navigate(self,delta):
        self.index = max(0,min(len(self.ids)-1,self.index+delta))
        self.show_image()

    def show_image(self):
        tile = self.tile(); key = tile.item.id
        self.caption.setText(f'{self.index+1} / {len(self.ids)}  •  {Path(tile.item.path).name}'+('  •  Excluded' if tile.item.excluded else ''))
        self.previous.setEnabled(self.index>0); self.next.setEnabled(self.index<len(self.ids)-1)
        self.undo_button.setEnabled(bool(self.history))
        self.view.start = self.view.end = None
        self.view.image = None; self.view.message = self.errors.get(key,'Loading image…')
        if key in self.cache:
            self.cache.move_to_end(key)
            image = self.cache[key].transformed(QTransform().rotate(tile.rotation))
            if tile.image_crop:
                x,y,right,bottom = crop_bounds(tile.image_crop,image.width(),image.height())
                image = image.copy(x,y,right-x,bottom-y)
            self.view.image = image
        for control in (self.rotate_left,self.rotate_right): control.setEnabled(self.view.image is not None)
        self.view.update()
        self.owner.select(key)
        # Current photo first, then its immediate neighbors. Cache is bounded to three previews.
        wanted = self.ids[max(0,self.index-1):self.index+2]
        for identity in [key]+[k for k in wanted if k!=key]: self.load(identity)

    def load(self,key):
        if key in self.cache or key in self.pending or key in self.errors or len(self.pending)>=3: return
        tile = copy.deepcopy(next(t for t in self.owner.project.tiles if t.item.id==key))
        tile.rotation = 0; tile.image_crop = None
        self.pending.add(key)
        task = Task(lambda:qimage(source_image(tile,preview=True)))
        self.jobs.add(task)
        def ready(image):
            self.pending.discard(key)
            if self.closed: return
            wanted = self.ids[max(0,self.index-1):self.index+2]
            if key not in wanted:
                if self.ids[self.index] not in self.cache: self.show_image()
                return
            self.cache[key] = image
            for old in list(self.cache):
                if old not in wanted: del self.cache[old]
            if key==self.ids[self.index]: self.show_image()
        def failed(message):
            self.pending.discard(key)
            if self.closed: return
            self.errors[key] = 'Could not load image:\n'+message
            if key==self.ids[self.index] or self.ids[self.index] not in self.cache: self.show_image()
        task.signals.result.connect(ready); task.signals.error.connect(failed)
        task.signals.done.connect(lambda:self.jobs.discard(task)); self.pool.start(task)

    def edit(self,fn):
        before = copy.deepcopy(self.tile())
        self.owner.change(lambda:fn(self.tile()))
        if self.tile()!=before: self.history.append((before.item.id,before))
        self.show_image()

    def crop(self,rect): self.edit(lambda tile:tile.crop_image(rect))
    def rotate(self,degrees): self.edit(lambda tile:tile.rotate(degrees))

    def undo(self):
        if not self.history: return
        key,before = self.history.pop()
        def restore():
            index = next(i for i,t in enumerate(self.owner.project.tiles) if t.item.id==key)
            self.owner.project.tiles[index] = before
        self.owner.change(restore)
        self.index = self.ids.index(key); self.show_image()

    def done(self,result):
        self.closed = True
        self.pool.clear(); self.pool.waitForDone()
        self.cache.clear(); self.view.image=None
        self.owner.save()
        super().done(result)
