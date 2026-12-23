"""Non-activating dictation controls and Windows text delivery."""
import ctypes as ct
from ctypes import wintypes as w
import re
from PySide6.QtCore import Qt
from PySide6.QtWidgets import QWidget,QPushButton,QHBoxLayout,QLabel,QProgressBar,QApplication
from PySide6.QtGui import QCursor

class GuiInfo(ct.Structure):
    _fields_ = [("size",w.DWORD),("flags",w.DWORD)] + [
        (n,w.HWND) for n in ("active","focus","capture","menu","move","caret")] + [("rect",w.RECT)]

def focus():
    g=GuiInfo()
    g.size=ct.sizeof(g)
    if not ct.windll.user32.GetGUIThreadInfo(0,ct.byref(g)) or not g.focus:
        return None
    return g.active,g.focus

def modifiers():
    return any(ct.windll.user32.GetAsyncKeyState(k)&0x8000 for k in (16,17,18,91,92))

class Key(ct.Structure):
    _fields_=[("vk",w.WORD),("scan",w.WORD),("flags",w.DWORD),("time",w.DWORD),("extra",ct.c_size_t)]

class Payload(ct.Union):
    _fields_=[("key",Key),("mouse",ct.c_byte*(32 if ct.sizeof(ct.c_void_p)==8 else 24))]

class Input(ct.Structure):
    _fields_=[("kind",w.DWORD),("data",Payload)]

def insert(text,target):
    # A single batch preserves surrogate pairs and never overwrites the clipboard.
    events=[]
    raw=text.encode("utf-16-le")
    for i in range(0,len(raw),2):
        unit=int.from_bytes(raw[i:i+2],"little")
        if unit==10:
            # Shift+Enter for a line break in common Windows chat editors.
            for vk,flag in ((16,0),(13,0),(13,2),(16,2)):
                events.append(Input(1,Payload(key=Key(vk,0,flag,0,0))))
        else:
            for flag in (4,6):
                events.append(Input(1,Payload(key=Key(0,unit,flag,0,0))))
    if not events or not target or focus()!=target or modifiers():
        return False
    batch=(Input*len(events))(*events)
    return ct.windll.user32.SendInput(len(events),batch,ct.sizeof(Input))==len(events)

def last_sentence(text):
    parts=re.split(r"(?<=[.!?।])\s+|\n+",text.rstrip())
    return parts[-1] if parts else ""

def delete_sentence(text,target):
    # Verify the actual preceding text using UI Automation before selecting it.
    import subprocess,os
    phrase=last_sentence(text)
    if not phrase or len(phrase)>500 or focus()!=target:
        return False
    script=r"""
    $ErrorActionPreference='Stop'
    Add-Type -AssemblyName UIAutomationClient,UIAutomationTypes
    $e=[Windows.Automation.AutomationElement]::FocusedElement
    if ($e.Current.IsPassword) {exit 2}
    $t=$e.GetCurrentPattern([Windows.Automation.TextPattern]::Pattern)
    $sel=$t.GetSelection()
    if ($sel.Length -ne 1 -or $sel[0].GetText(-1).Length -ne 0) {exit 3}
    $r=$sel[0].Clone()
    $r.MoveEndpointByUnit([Windows.Automation.Text.TextPatternRangeEndpoint]::Start,[Windows.Automation.Text.TextUnit]::Character,-$env:PET_LAST.Length) | Out-Null
    if ($r.GetText(-1) -cne $env:PET_LAST) {exit 4}
    $r.Select()
    """
    try:
        result=subprocess.run(["powershell.exe","-NoProfile","-NonInteractive","-Command",script],
            env=dict(os.environ,PET_LAST=phrase),capture_output=True,timeout=4,creationflags=subprocess.CREATE_NO_WINDOW)
        if result.returncode or focus()!=target or modifiers():
            return False
        from src.voice_typing import _send_win_key_combo
        _send_win_key_combo([8])
        return True
    except (OSError,subprocess.TimeoutExpired):
        return False

class MicBar(QWidget):
    def __init__(self,manager):
        super().__init__(None,Qt.Tool|Qt.FramelessWindowHint|Qt.WindowStaysOnTopHint|Qt.WindowDoesNotAcceptFocus)
        self.setAttribute(Qt.WA_ShowWithoutActivating)
        self.setStyleSheet("""
        QWidget {background:#101827;color:#eef5ff;font:10pt 'Segoe UI';}
        QPushButton {background:#263753;border-radius:6px;padding:7px 11px;}
        QPushButton:hover {background:#395074;}
        QPushButton#finish {background:#087861;}
        QProgressBar {border:none;background:#33435d;}
        QProgressBar::chunk {background:#41dfb5;}""")
        row=QHBoxLayout(self)
        self.status=QLabel()
        self.status.setTextFormat(Qt.PlainText)
        self.status.setFixedWidth(190)
        row.addWidget(self.status)
        self.meter=QProgressBar()
        self.meter.setTextVisible(False)
        self.meter.setFixedSize(42,7)
        row.addWidget(self.meter)
        self.pause=self.button(row,"Pause",manager.pause)
        self.finish=self.button(row,"Finish",manager.finish)
        self.finish.setObjectName("finish")
        self.button(row,"Cancel · Esc",manager.stop)

    def button(self,row,label,slot):
        b=QPushButton(label)
        b.setFocusPolicy(Qt.NoFocus)
        b.clicked.connect(slot)
        row.addWidget(b)
        return b

    def present(self,s):
        self.update_state(s)
        self.adjustSize()
        rect=(QApplication.screenAt(QCursor.pos()) or QApplication.primaryScreen()).availableGeometry()
        self.move(rect.center().x()-self.width()//2,rect.bottom()-self.height()-40)
        self.show()

    def update_state(self,s):
        busy=s.finish.is_set() or s.done.is_set()
        paused=s.paused.is_set() or s.voice_pause
        self.pause.setText("Resume" if paused else "Pause")
        self.pause.setEnabled(not busy)
        self.finish.setEnabled(not busy)
        self.meter.setValue(0 if busy or s.paused.is_set() else s.level)
        msg="Finishing…" if busy else "Paused • mic listening" if s.voice_pause else "Paused" if paused else s.preview[-23:] or ("Hold • release to type" if s.hold else "Listening • "+s._settings.voice_typing_script)
        self.status.setText(msg)


def over_bar(bar,x,y):
    if not bar.isVisible():
        return False
    rect=w.RECT()
    if not ct.windll.user32.GetWindowRect(w.HWND(int(bar.winId())),ct.byref(rect)):
        return False
    return rect.left<=x<rect.right and rect.top<=y<rect.bottom
