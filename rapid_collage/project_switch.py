"""Preserve the current workspace before starting a blank one."""
import copy
from datetime import datetime
from pathlib import Path
import uuid
from PySide6.QtCore import QObject,QRunnable,Signal
from PySide6.QtGui import QShortcut,QKeySequence

class _Signals(QObject):
    done=Signal(str)
    failed=Signal(str)

class _Checkpoint(QRunnable):
    def __init__(self,snapshot,path):
        super().__init__(); self.snapshot=snapshot; self.path=path; self.signals=_Signals()
    def run(self):
        try:
            self.snapshot.save(self.path); self.signals.done.emit(str(self.path))
        except Exception as exc: self.signals.failed.emit(str(exc))

def shortcut(window,callback):
    action=QShortcut(QKeySequence('Ctrl+N'),window); action.activated.connect(callback)
    window.new_project_shortcut=action

def preserve_and_reset(window,snapshot,named_path,recovery,has_content,suffix,reset,error):
    if getattr(window,'_starting_project',False): return
    window.save_timer.stop()
    if not has_content and not named_path:
        window.last_project_backup=None; reset(); return
    destination=Path(named_path) if named_path else Path(recovery).parent/'projects'/('Untitled-'+datetime.now().strftime('%Y%m%d-%H%M%S')+'-'+uuid.uuid4().hex[:8]+suffix)
    task=_Checkpoint(copy.deepcopy(snapshot),destination)
    window._starting_project=True; window._project_switch_task=task; window.centralWidget().setEnabled(False)
    def finish(path):
        window._starting_project=False; window.centralWidget().setEnabled(True); window.last_project_backup=path
        reset(); window.statusBar().showMessage('New workspace. Previous work saved to: '+path,30000)
    def failed(message):
        window._starting_project=False; window.centralWidget().setEnabled(True)
        error('Could not preserve the current workspace. Nothing was reset. '+message)
    task.signals.done.connect(finish); task.signals.failed.connect(failed); window.save_pool.start(task)
