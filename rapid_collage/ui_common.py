from PySide6.QtWidgets import QPushButton, QDoubleSpinBox

STYLE = '''
QWidget { background:#191e27; color:#e2e8f2; font-family:"Segoe UI"; font-size:13px; }
QMainWindow { background:#101319; }
QPushButton, QComboBox, QSpinBox, QDoubleSpinBox, QLineEdit { background:#283140; border:1px solid #3a465a; border-radius:5px; padding:6px; }
QPushButton:hover { background:#35455d; border-color:#6db8ff; }
QPushButton:disabled { color:#667085; }
QPushButton#primary { background:#287dc4; color:white; border:0; }
QLabel#title { font-size:20px; font-weight:600; }
QListWidget { background:#121720; border:0; padding:4px; }
QListWidget::item { border-radius:5px; padding:3px; }
QListWidget::item:selected { background:#285581; }
QGroupBox { border:1px solid #343e50; border-radius:6px; margin-top:12px; padding-top:15px; }
QGroupBox::title { subcontrol-origin:margin; left:10px; }
QProgressBar { border:0; background:#303846; border-radius:3px; text-align:center; }
QProgressBar::chunk { background:#459bda; border-radius:3px; }
QToolTip { color:white; background:#283140; border:1px solid #526176; }
'''

def button(text, callback, primary=False):
    result = QPushButton(text)
    result.clicked.connect(callback)
    if primary:
        result.setObjectName('primary')
    return result

def number(lo, hi, step, decimals=2):
    box = QDoubleSpinBox()
    box.setRange(lo, hi)
    box.setSingleStep(step)
    box.setDecimals(decimals)
    box.setKeyboardTracking(False)
    return box

