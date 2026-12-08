import pytest
import os
import subprocess
import sys
from PySide6.QtWidgets import QApplication
from PySide6.QtCore import QCoreApplication,QEvent

@pytest.hookimpl(tryfirst=True)
def pytest_pyfunc_call(pyfuncitem):
    if pyfuncitem.path.name not in ('test_ui.py','test_beat_ui.py') or os.environ.get('RAPID_QT_TEST_CHILD'):
        return None
    env=dict(os.environ,RAPID_QT_TEST_CHILD='1')
    result=subprocess.run([sys.executable,'-m','pytest',pyfuncitem.nodeid,'-q'],
                          cwd=pyfuncitem.config.rootpath,env=env,capture_output=True,text=True,timeout=90)
    assert result.returncode==0,result.stdout+'\n'+result.stderr
    return True

@pytest.fixture(scope='session',autouse=True)
def qt_application_lifetime():
    # Qt multimedia must not outlive an application and then be reused with a
    # second QApplication in the same process across test modules.
    app=QApplication.instance() or QApplication([])
    yield app
    app.processEvents()

@pytest.fixture(autouse=True)
def release_closed_test_windows(qt_application_lifetime):
    yield
    app=qt_application_lifetime
    app.processEvents()
    # Tests retain Python references through signal closures. Dispose Qt's
    # native player/audio resources before the next window/backend is created.
    for widget in QApplication.topLevelWidgets():
        if not widget.isVisible(): widget.deleteLater()
    QCoreApplication.sendPostedEvents(None,QEvent.Type.DeferredDelete)
    app.processEvents()
