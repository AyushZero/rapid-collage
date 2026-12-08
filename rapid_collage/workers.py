from collections import OrderedDict
import threading
from PySide6.QtCore import QObject, QRunnable, Signal, QThreadPool
from PySide6.QtGui import QImage
from .media import read_photo, video_frame, probe

class Signals(QObject):
    result = Signal(object)
    error = Signal(str)
    done = Signal()
    progress = Signal(int, int, str, float)

class Task(QRunnable):
    def __init__(self, fn):
        super().__init__()
        self.fn, self.signals = fn, Signals()

    def run(self):
        try:
            self.signals.result.emit(self.fn())
        except Exception as exc:
            self.signals.error.emit(str(exc))
        finally:
            self.signals.done.emit()

def qimage(image):
    image = image.convert('RGB')
    return QImage(image.tobytes(), image.width, image.height, image.width*3, QImage.Format.Format_RGB888).copy()

class PreviewLoader(QObject):
    ready = Signal(str, object, object, str)
    def __init__(self, parent=None, budget=192*1024*1024):
        super().__init__(parent)
        self.pool = QThreadPool(self)
        self.pool.setMaxThreadCount(2)
        self.cache = OrderedDict()
        self.bytes = 0
        self.budget = budget
        self.pending = {}
        self.generation = 0

    def navigate(self, items):
        self.generation += 1
        wanted = {i.id for i in items}
        self.pool.clear()
        for key, (event, task) in self.pending.items():
            event.set()
        self.pending.clear()
        for item in items:
            if item.id in self.cache:
                image, info = self.cache[item.id]
                self.cache.move_to_end(item.id)
                self.ready.emit(item.id, image, info, '')
                continue
            event = threading.Event()
            generation = self.generation
            def load(i=item, cancel=event, gen=generation):
                if cancel.is_set():
                    return None
                if i.kind == 'photo':
                    image, size = read_photo(i.path, 1800)
                    info = (*size, 0)
                else:
                    w, h, duration, _ = probe(i.path)
                    image = video_frame(i.path, i.frame_time if i.frame_time is not None else i.trim_start, 1280, cancel)
                    info = (w, h, duration)
                return i.id, qimage(image), info, gen
            task = Task(load)
            task.signals.result.connect(self.finished)
            task.signals.error.connect(lambda error, key=item.id, gen=generation: self.failed(key, gen, error))
            self.pending[item.id] = (event, task)
            self.pool.start(task)

    def failed(self, key, gen, error):
        if gen == self.generation:
            self.ready.emit(key, None, None, error)

    def finished(self, result):
        if not result:
            return
        key, image, info, gen = result
        if gen != self.generation:
            return
        self.pending.pop(key, None)
        self.cache[key] = (image, info)
        self.bytes += image.sizeInBytes()
        while self.bytes > self.budget and len(self.cache) > 1:
            _, (old, _) = self.cache.popitem(last=False)
            self.bytes -= old.sizeInBytes()
        self.ready.emit(key, image, info, '')

    def stop(self):
        for event, _ in self.pending.values():
            event.set()
        self.pool.clear()
        self.pool.waitForDone()
