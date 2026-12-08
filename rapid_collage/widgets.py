from PySide6.QtCore import Qt, QRectF, Signal
from PySide6.QtGui import QPainter, QColor, QPen, QTransform
from PySide6.QtWidgets import QWidget, QListWidget, QAbstractItemView
from .geometry import for_item

class Canvas(QWidget):
    change = Signal(dict)
    begin = Signal()
    end = Signal()
    def __init__(self):
        super().__init__()
        self.setMinimumSize(160, 120)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.image = None
        self.item = None
        self.cw, self.ch = 1080, 1920
        self.grid = False
        self.message = 'Import a folder to begin'
        self.drag = None

    def rect_canvas(self):
        scale = min((self.width()-40)/self.cw, (self.height()-40)/self.ch)
        w, h = self.cw*scale, self.ch*scale
        return QRectF((self.width()-w)/2, (self.height()-h)/2, w, h)

    def paintEvent(self, event):
        painter = QPainter(self)
        painter.fillRect(self.rect(), QColor('#101319'))
        rect = self.rect_canvas()
        painter.fillRect(rect, Qt.GlobalColor.black)
        if self.image is not None and self.item:
            painter.save()
            painter.setClipRect(rect)
            image = self.image.transformed(QTransform().rotate(self.item.rotation))
            # Use original dimensions so downscaling cannot change crop geometry.
            p = for_item(self.item, self.item.width or self.image.width(), self.item.height or self.image.height(), self.cw, self.ch)
            scale = rect.width()/self.cw
            dest = QRectF(rect.x()+p.left*scale, rect.y()+p.top*scale, p.width*scale, p.height*scale)
            painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
            painter.drawImage(dest, image)
            painter.restore()
        else:
            painter.setPen(QColor('#a4afbf'))
            painter.drawText(self.rect().adjusted(40,40,-40,-40), Qt.AlignmentFlag.AlignCenter | Qt.TextFlag.TextWordWrap, self.message)
        painter.setPen(QPen(QColor('#556174'), 1))
        painter.drawRect(rect)
        if self.grid:
            painter.setPen(QPen(QColor(255,255,255,95), 1))
            for n in (1,2):
                x, y = rect.x()+rect.width()*n/3, rect.y()+rect.height()*n/3
                painter.drawLine(x, rect.top(), x, rect.bottom())
                painter.drawLine(rect.left(), y, rect.right(), y)

    def mousePressEvent(self, event):
        if event.button() == Qt.MouseButton.LeftButton and self.item:
            self.setFocus()
            self.begin.emit()
            self.drag = (event.position(), self.item.x, self.item.y)

    def mouseMoveEvent(self, event):
        if self.drag:
            start, x, y = self.drag
            rect = self.rect_canvas()
            delta = event.position()-start
            self.change.emit({'x': max(-2,min(2,x+delta.x()/rect.width())), 'y': max(-2,min(2,y+delta.y()/rect.height()))})

    def mouseReleaseEvent(self, event):
        if self.drag:
            self.drag = None
            self.end.emit()

    def wheelEvent(self, event):
        if self.item:
            self.begin.emit()
            self.change.emit({'zoom': max(.1,min(8,self.item.zoom*1.1**(event.angleDelta().y()/120)))})
            self.end.emit()
            event.accept()

class TrimBar(QWidget):
    seek = Signal(float)
    trim = Signal(float, float)
    begin = Signal()
    end = Signal()
    def __init__(self):
        super().__init__()
        self.setMinimumHeight(38)
        self.duration = self.start = self.position = 0
        self.finish = 0
        self.handle = None
        self.setToolTip('Drag the blue handles to trim. Click the track to seek. I / O set boundaries at playhead.')

    def px(self, value):
        return 12+(self.width()-24)*value/max(.001,self.duration)

    def paintEvent(self, event):
        p = QPainter(self)
        p.fillRect(12, 12, self.width()-24, 14, QColor('#303846'))
        p.fillRect(QRectF(self.px(self.start),12,self.px(self.finish)-self.px(self.start),14), QColor('#315f91'))
        for value in (self.start, self.finish):
            p.fillRect(QRectF(self.px(value)-4,5,8,28), QColor('#6db8ff'))
        p.setPen(QPen(QColor('white'),2))
        p.drawLine(int(self.px(self.position)),2,int(self.px(self.position)),36)

    def mousePressEvent(self, event):
        x = event.position().x()
        distances = [(abs(x-self.px(self.start)), 'start'), (abs(x-self.px(self.finish)), 'finish')]
        distance, handle = min(distances)
        self.handle = handle if distance < 12 else 'seek'
        self.begin.emit()
        self.mouseMoveEvent(event)

    def mouseMoveEvent(self, event):
        if self.handle:
            value = max(0,min(self.duration,(event.position().x()-12)/max(1,self.width()-24)*self.duration))
            if self.handle == 'seek':
                self.seek.emit(value)
            elif self.handle == 'start':
                self.start = min(value,max(0,self.finish-.001))
                self.trim.emit(self.start,self.finish)
            else:
                self.finish = max(value,min(self.duration,self.start+.001))
                self.trim.emit(self.start,self.finish)
            self.update()

    def mouseReleaseEvent(self, event):
        self.handle = None
        self.end.emit()

class Filmstrip(QListWidget):
    reordered = Signal()
    def __init__(self):
        super().__init__()
        self.setViewMode(QListWidget.ViewMode.IconMode)
        self.setFlow(QListWidget.Flow.LeftToRight)
        self.setWrapping(False)
        self.setMovement(QListWidget.Movement.Snap)
        self.setDragDropMode(QAbstractItemView.DragDropMode.InternalMove)
        self.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        self.setFixedHeight(128)
        self.setHorizontalScrollMode(QAbstractItemView.ScrollMode.ScrollPerPixel)

    def dropEvent(self, event):
        super().dropEvent(event)
        self.reordered.emit()
