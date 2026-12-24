"""Local-only recording and A/B listening test. No microphone opens until requested."""
from dataclasses import replace
from threading import Event, Thread
from PySide6.QtCore import Signal
from PySide6.QtWidgets import (QWidget,QFormLayout,QLabel,QComboBox,QSpinBox,QPushButton,
    QHBoxLayout,QVBoxLayout,QScrollArea)
from src.settings_controls import DropDown, Choice
from src import audio_quality as aq
from src.audio_stream import Stream

class AudioPanel(QScrollArea):
    result=Signal(object)
    def __init__(self,dlg,s):
        super().__init__()
        self.dlg=dlg
        self.s=s
        self.setWidgetResizable(True)
        page=QWidget()
        self.setWidget(page)
        col=QVBoxLayout(page)
        col.setContentsMargins(20,16,20,16)
        col.addWidget(dlg._label("Audio Quality","PageTitle"))
        form=QFormLayout()
        col.addLayout(form)
        def combo(label,items,value):
            box=DropDown()
            box.addItems(items)
            box.setCurrentText(value)
            form.addRow(label,box)
            return box
        def preset(label, low, high, value, names):
            box = Choice(max(low,min(high,value)), names if len(names)>1 else range(low, high+1, 5),
                         lambda n: names.get(n, f"{n}%"))
            form.addRow(label, box)
            return box
        self.device=combo("Microphone",["Windows default"],"")
        self.device.setSizeAdjustPolicy(QComboBox.AdjustToMinimumContentsLengthWithIcon)
        self.device.setMinimumContentsLength(18)
        try:
            for _,name in aq.devices():
                self.device.addItem(name,name)
        except Exception:
            pass
        if s.mic_name:
            if self.device.findData(s.mic_name)<0:
                self.device.addItem("Disconnected • "+s.mic_name,s.mic_name)
            self.device.setCurrentIndex(self.device.findData(s.mic_name))
        self.mode=combo("Room profile",aq.MODES,s.audio_mode)
        self.sensitivity=preset("Mic sensitivity",50,180,s.mic_sensitivity,
            {75:"Low • 75%",100:"Medium • 100% (recommended)",135:"High • 135%"})
        self.eq=combo("Voice EQ",aq.EQ,s.speaker_eq)
        self.speed=preset("Speaking speed",80,125,s.voice_speed,
            {85:"Slow • 85%",100:"Normal • 100% (recommended)",115:"Fast • 115%"})
        self.volume=preset("Pet volume",10,150,s.voice_volume,{100:"Normal • 100% (recommended)"})
        self.floor=s.mic_floor
        self.floor_label=QLabel()
        form.addRow("Noise floor",self.floor_label)
        self.device.currentIndexChanged.connect(self.reset_floor)
        self.update_floor()
        help_text = QLabel("Choose your input device and room. Lower sensitivity for background noise. EQ changes the tone of replies. Calibrate in silence to measure room noise.")
        help_text.setWordWrap(True)
        help_text.setObjectName("HintText")
        col.addWidget(help_text)
        self.status=QLabel("Use Auto first. Noisy Room filters more. Headphones skips echo subtraction. Low CPU uses energy detection.")
        self.status.setWordWrap(True)
        col.addWidget(self.status)
        self.buttons=[]
        self.raw=self.clean=b""
        self.token=None
        for group in ((("Calibrate • quiet 2s","floor"),("Record • speak 4s","record")),
                      (("Play original","raw"),("Play cleaned","clean"))):
            row=QHBoxLayout()
            for name,key in group:
                b=QPushButton(name)
                b.clicked.connect(lambda checked=False,k=key:self.start(k))
                self.buttons.append(b)
                row.addWidget(b)
            col.addLayout(row)
        self.stop_btn=QPushButton("Stop test")
        self.stop_btn.clicked.connect(self.cancel)
        col.addWidget(self.stop_btn)
        note=QLabel("Samples stay in memory until you close Settings. Playback compares mic input at 16 kHz. Voice EQ and speed apply to spoken replies. Save Changes to keep your settings.")
        note.setWordWrap(True)
        col.addWidget(note)
        col.addStretch()
        self.result.connect(self.complete)
        dlg.finished.connect(self.cancel)
        self.controls()

    def reset_floor(self):
        self.floor=55
        self.raw=self.clean=b""
        self.update_floor()
        self.controls()

    def update_floor(self):
        self.floor_label.setText(f"{self.floor} RMS • adaptive")

    def values(self):
        return dict(mic_name=self.device.currentData() or "",mic_floor=int(self.floor),
            audio_mode=self.mode.currentText(),mic_sensitivity=self.sensitivity.value(),
            voice_speed=self.speed.value(),voice_volume=self.volume.value(),speaker_eq=self.eq.currentText())

    def controls(self):
        idle=self.token is None
        for i,b in enumerate(self.buttons):
            b.setEnabled(idle and (i<2 or bool(self.raw)))
        self.stop_btn.setEnabled(not idle)
        for box in (self.device,self.mode,self.sensitivity,self.eq,self.volume,self.speed):
            box.setEnabled(idle)

    def cancel(self,*_):
        if self.token:
            self.token.set()
        if _ or not self.dlg.isVisible():
            self.raw=self.clean=b""

    def start(self,key):
        if self.token:
            return
        if key in ("floor","record") and not self.dlg._mic_allowed:
            self.status.setText("Unlock the mic and end other voice sessions first.")
            return
        self.token=Event()
        self.controls()
        self.dlg._mic_btn.setEnabled(False)
        self.dlg.mic_test.emit(key in ("floor","record"))
        self.status.setText({"floor":"Stay quiet for 2 seconds…","record":"Speak now for 4 seconds…"}.get(key,"Playing…"))
        Thread(target=self.worker,args=(self.token,key,replace(self.s,**self.values())),daemon=True).start()

    def worker(self,token,key,settings):
        value=None
        try:
            import sounddevice as sd
            options=dict(samplerate=16000,channels=1,dtype="int16",blocksize=800)
            if token.is_set():
                raise RuntimeError("Test stopped")
            if key in ("raw","clean"):
                data=getattr(self,key)
                with Stream(sd.RawOutputStream, playback=True, **options) as stream:
                    for i in range(0,len(data),1600):
                        if token.is_set():
                            break
                        stream.write(data[i:i+1600])
            else:
                frames=[]
                with Stream(sd.RawInputStream, settings=settings, **options) as stream:
                    for _ in range(40 if key=="floor" else 80):
                        if token.is_set():
                            break
                        frames.append(bytes(stream.read(800)[0]))
                if not token.is_set():
                    if key=="floor":
                        value=aq.calibrate(frames)
                    else:
                        c=aq.Cleaner(settings)
                        value=b"".join(frames),b"".join(c.process(x) for x in frames)
        except Exception as exc:
            key,value="error",str(exc)
        try:
            self.result.emit((token,key,value))
        except RuntimeError:
            pass

    def complete(self,result):
        token,key,value=result
        if token is not self.token:
            return
        self.token=None
        self.dlg.mic_test.emit(False)
        self.dlg._mic_btn.setEnabled(self.dlg._mic_allowed)
        if token.is_set():
            self.status.setText("Test stopped.")
        elif key=="floor":
            self.floor=value
            self.update_floor()
            self.status.setText("Calibrated. Record a sample to compare.")
        elif key=="record":
            self.raw,self.clean=value
            self.status.setText("Compare original and cleaned audio. Record again after changing the mic settings.")
        else:
            self.status.setText(value if key=="error" else "Playback complete.")
        self.controls()

