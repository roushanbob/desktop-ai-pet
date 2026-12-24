"""Non-activating dictation controls and Windows text delivery."""
import ctypes as ct
from ctypes import wintypes as w
import re
from PySide6.QtCore import Qt
from PySide6.QtWidgets import QWidget,QPushButton,QHBoxLayout,QLabel,QApplication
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


def revise(target, old, new, *, temporary=False):
    """Replace only a verified suffix in an unselected native Windows editor."""
    if not target or focus()!=target or modifiers() or any(c in old+new for c in "\r\n\0"):
        return False
    hwnd = target[1]
    try:
        import win32gui
        cls = win32gui.GetClassName(hwnd).lower()
        if cls!="edit" and not cls.startswith("richedit"):
            return False
        if win32gui.GetWindowLong(hwnd,-16) & (0x20|0x800):
            return False
        def send(msg, wp=0, lp=0):
            result = ct.c_size_t()
            if not ct.windll.user32.SendMessageTimeoutW(w.HWND(hwnd),msg,w.WPARAM(wp),w.LPARAM(lp),
                                                       2,150,ct.byref(result)):
                raise OSError("Unresponsive editor")
            return result.value
        def selection():
            a,b = w.DWORD(),w.DWORD()
            send(0xB0,ct.addressof(a),ct.addressof(b))
            return a.value,b.value
        def units(value):
            return len(value.encode("utf-16-le"))//2
        a,b = selection()
        if a!=b or a<units(old) or send(0x0E)>65535:
            return False
        if old:
            buf = ct.create_unicode_buffer(65537)
            send(0x0D,len(buf),ct.addressof(buf))
            data = buf.value
            if cls.startswith("richedit"):
                data = data.replace("\r\n","\r")
            prefix = data.encode("utf-16-le")[:a*2]
            if len(prefix)!=a*2 or not prefix.endswith(old.encode("utf-16-le")):
                return False
        if focus()!=target or selection()!=(a,b) or modifiers():
            return False
        start = a-units(old)
        if old:
            send(0xB1,start,a)
            if selection()!=(start,a) or focus()!=target:
                return False
        value = ct.create_unicode_buffer(new)
        send(0xC2,int(not temporary),ct.addressof(value))
        end = start+units(new)
        return selection()==(end,end)
    except Exception:
        return False

def last_sentence(text):
    parts=re.split(r"(?<=[.!?।])\s+|\n+",text.rstrip())
    return parts[-1] if parts else ""

def delete_sentence(text,target,line=False,replacement=""):
    # Verify the actual preceding text using UI Automation before selecting it.
    import subprocess,os
    phrase=text.split("\n")[-1] if line else last_sentence(text)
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
        if replacement:
            return insert(replacement,target)
        from src.voice_typing import _send_win_key_combo
        _send_win_key_combo([8])
        return True
    except (OSError,subprocess.TimeoutExpired):
        return False

from PySide6.QtCore import QRectF
from PySide6.QtGui import QColor, QPainter, QPen, QLinearGradient


class Wave(QWidget):
    def __init__(self):
        super().__init__()
        self.setFixedSize(71,32)
        self.values = [0.0]*15

    def setValue(self, level):
        self.values = self.values[1:]+[min(1.,(max(0,level)/75)**.65)]
        self.update()

    def paintEvent(self,event):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        for i, level in enumerate(self.values):
            h = 3+level*(22-abs(7-i)*1.6)
            p.setPen(Qt.NoPen)
            p.setBrush(QColor("#94f4c5" if level>.03 else "#66716e"))
            p.drawRoundedRect(QRectF(i*4.8,16-h/2,3,h),1.5,1.5)


class Control(QPushButton):
    def __init__(self,name):
        super().__init__()
        self.name = name
        self.setFixedSize(32,32)
        self.setCursor(Qt.PointingHandCursor)
        self.setAccessibleName(name)
        self.setToolTip(name)

    def paintEvent(self,event):
        p=QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        done=self.name=="Finish"
        p.setOpacity(1 if self.isEnabled() else .42)
        p.setPen(Qt.NoPen)
        p.setBrush(QColor(("#b2ffda" if self.underMouse() else "#8deab8") if done else
                          ("#414348" if self.underMouse() else "#292b30")))
        p.drawEllipse(0,0,32,32)
        p.setPen(QPen(QColor("#10241c" if done else "#f8f9fa"),2,Qt.SolidLine,Qt.RoundCap))
        if done:
            p.drawLine(10,16,14,20)
            p.drawLine(14,20,22,12)
        elif self.name=="Pause":
            if self.text()=="Resume":
                p.drawLine(13,10,13,22)
                p.drawLine(13,10,22,16)
                p.drawLine(13,22,22,16)
            else:
                for x in (13,19):
                    p.drawLine(x,11,x,21)
        else:
            p.drawLine(11,11,21,21)
            p.drawLine(11,21,21,11)


class MicBar(QWidget):
    def __init__(self,manager):
        super().__init__(None,Qt.Tool|Qt.FramelessWindowHint|Qt.WindowStaysOnTopHint|Qt.WindowDoesNotAcceptFocus)
        self.setAttribute(Qt.WA_ShowWithoutActivating)
        self.setAttribute(Qt.WA_TranslucentBackground)
        self.setFixedSize(352,62)
        row=QHBoxLayout(self)
        row.setContentsMargins(14,10,14,10)
        row.setSpacing(7)
        self.button(row,"Cancel · Esc",manager.stop)
        self.meter=Wave()
        row.addWidget(self.meter)
        self.status=QLabel()
        self.status.setStyleSheet("color:#f6f7f8;font:600 13px 'Segoe UI';background:transparent")
        self.status.setTextFormat(Qt.PlainText)
        self.status.setAlignment(Qt.AlignCenter)
        self.status.setMinimumWidth(0)
        row.addWidget(self.status,1)
        self.confirm=QPushButton()
        self.confirm.setFixedSize(96,32)
        self.confirm.setStyleSheet("background:#ffceb7;color:#371800;border-radius:16px;font:600 13px 'Segoe UI'")
        self.confirm.setFocusPolicy(Qt.NoFocus)
        self.confirm.clicked.connect(manager.approve)
        self.confirm.hide()
        row.addWidget(self.confirm)
        self.pause=self.button(row,"Pause",manager.pause)
        self.finish=self.button(row,"Finish",manager.finish)

    def paintEvent(self,event):
        p=QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        p.setPen(Qt.NoPen)
        for n in range(4):
            p.setBrush(QColor(0,0,0,18))
            p.drawRoundedRect(QRectF(n,3+n,352-2*n,59-2*n),30-n,30-n)
        g=QLinearGradient(0,4,0,56)
        g.setColorAt(0,QColor("#232529"))
        g.setColorAt(1,QColor("#111215"))
        p.setBrush(g)
        p.setPen(QPen(QColor("#494b50"),1))
        p.drawRoundedRect(QRectF(4,4,344,52),26,26)

    def button(self,row,label,slot):
        b=Control(label)
        b.setFocusPolicy(Qt.NoFocus)
        b.clicked.connect(slot)
        row.addWidget(b)
        return b

    def present(self,s):
        self.update_state(s)
        rect=(QApplication.screenAt(QCursor.pos()) or QApplication.primaryScreen()).availableGeometry()
        self.move(rect.center().x()-self.width()//2,rect.bottom()-self.height()-26)
        self.show()

    def update_state(self,s):
        busy=s.finish.is_set() or s.done.is_set()
        paused=s.paused.is_set() or s.voice_pause
        pending=bool(s.pending_action)
        self.confirm.setVisible(pending)
        self.pause.setVisible(not pending)
        self.finish.setVisible(not pending)
        self.meter.setVisible(not pending)
        self.meter.setValue(0 if busy or paused else s.level)
        if pending:
            enter=s.pending_action=="enter"
            self.confirm.setText("Press Enter" if enter else "Clear all")
            self.confirm.setEnabled(s.done.is_set())
            self.status.setText("Send / Enter?" if enter else "Delete all text?")
            return
        self.pause.setText("Resume" if paused else "Pause")
        self.pause.setToolTip(self.pause.text())
        self.pause.setAccessibleName(self.pause.text())
        self.pause.setEnabled(not busy)
        self.finish.setEnabled(not busy)
        mode = {"English":"EN","Hindi":"HI"}.get(s.translation,"")
        msg = ("Finishing…" if busy else "Paused" if paused else
               "Transcribing…" if s.processing else s.preview or ("Hold to talk" if s.hold else "Listening"))
        prefix = "→ "+mode+"   " if mode else ""
        metrics=self.status.fontMetrics()
        self.status.setText(prefix+metrics.elidedText(msg,Qt.ElideLeft,128-metrics.horizontalAdvance(prefix)))

def over_bar(bar,x,y):
    if not bar.isVisible():
        return False
    rect=w.RECT()
    if not ct.windll.user32.GetWindowRect(w.HWND(int(bar.winId())),ct.byref(rect)):
        return False
    return rect.left<=x<rect.right and rect.top<=y<rect.bottom
