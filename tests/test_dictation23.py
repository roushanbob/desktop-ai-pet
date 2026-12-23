import threading
import time
import pytest
from src.voice_typing import Session, VoiceTypingManager, parse_dictation_action, format_phrase
from src.config import AppSettings

SPEECH = b"\x01\x10\x01\xf0"*400
SILENCE = b"\0"*1600

class Stream:
    def __init__(self,s,blocks):
        self.s=s
        self.blocks=iter(blocks)

    def read(self,n):
        assert n==800
        block=next(self.blocks,None)
        if block is None:
            self.s.finish.set()
            return SILENCE,False
        return block,False

@pytest.mark.parametrize("cmd,action",[
    ("typing band karo","stop"),("टाइपिंग बंद करो।","stop"),
    ("nayi line","newline"),("thoda ruko","pause"),("fir se shuru karo","resume"),
    ("galti ho gayi","undo"),("Pichla sentence hatao","delete_sentence"),
    ("English mein likho","English"),("Hindi me likho","Hindi (Devanagari)"),
    ("Hinglish mein likho","Roman Hindi"),("please type stop typing here",None)])
def test_edits(cmd,action):
    assert parse_dictation_action(cmd)==action

def test_roman_and_formatting():
    assert format_phrase("मेरा नाम क्या है",AppSettings(voice_typing_script="Roman Hindi"),"")=="mera naam kya hai."
    assert format_phrase("one nayi line two",AppSettings(),"")=="one\ntwo"
    assert format_phrase("how are you doing",AppSettings(),"")=="how are you doing?"
    assert format_phrase("how are you doing",AppSettings(voice_typing_mode="Raw Exact"),"")=="how are you doing"

def test_flush_last_and_order():
    s=Session(AppSettings())
    s.capture(Stream(s,[SPEECH]*10+[SILENCE]*14+[SPEECH]*5))
    s.done.set()
    words=iter(["first phrase","last words"])
    s._transcribe_pcm=lambda *_:next(words)
    s.consume()
    assert list(s.events.queue)==[("text","first phrase"),("text","last words"),("end","")]

def test_background_and_cancel_inflight():
    manager=VoiceTypingManager(AppSettings())
    s=manager.session=Session(AppSettings())
    started=threading.Event()
    release=threading.Event()
    def slow(*_):
        started.set()
        release.wait(2)
        return "stale"
    s._transcribe_pcm=slow
    s.enqueue([SPEECH])
    t=threading.Thread(target=s.consume)
    t.start()
    assert started.wait(1)
    s.capture(Stream(s,[SPEECH]*8))
    assert s.audio.qsize()==1
    manager.stop()
    manager.session=Session(AppSettings())
    release.set()
    s.done.set()
    t.join(2)
    assert not t.is_alive() and s.events.empty() and manager.session.events.empty()

def test_pause_and_switch():
    s=Session(AppSettings())
    words=["thoda ruko","ignore these words","fir se shuru karo","English mein likho",
           "hello","nayi line","typing band karo","stale"]
    for _ in words:
        s.enqueue([SPEECH])
    s.done.set()
    s._transcribe_pcm=lambda *_:words.pop(0)
    s.consume()
    assert list(s.events.queue)==[("status","English"),("text","hello"),("text","\n"),("end","")]
    assert s._settings.voice_typing_script=="English"

def test_hold_and_release():
    m=VoiceTypingManager(AppSettings())
    s=m.session=Session(AppSettings(),hold=True)
    typed=[]
    m.text_ready.connect(typed.append)
    s.events.put(("text","hold"))
    m.poll()
    assert not typed
    m.finish()
    m.poll()
    assert typed==["hold"]

def test_toggle_twice(monkeypatch):
    started=threading.Event()
    def record(s):
        started.set()
        if s.finish.wait(2):
            s.enqueue([SPEECH])
        s.done.set()
    monkeypatch.setattr(Session,"record",record)
    monkeypatch.setattr(Session,"_transcribe_pcm",lambda *_:"last phrase")
    m=VoiceTypingManager(AppSettings())
    typed=[]
    m.text_ready.connect(typed.append)
    m.start_dictation()
    assert started.wait(1)
    m.start_dictation()
    for _ in range(100):
        m.poll()
        if not m.is_active():
            break
        time.sleep(.01)
    assert typed==["last phrase"] and not m.is_active()

def test_focus_change(monkeypatch):
    from src import main
    from types import SimpleNamespace
    m=VoiceTypingManager(AppSettings())
    m.session=Session(AppSettings())
    m.session.events.put(("text","never deliver"))
    fake=SimpleNamespace(_voice_typing=m,_locked=False,_target=(1,2),
                         _pet=SimpleNamespace(show_bubble=lambda *_:None))
    monkeypatch.setattr(main.dictation_ui,"focus",lambda:(1,3))
    main.DesktopPetApp._typing_tick(fake)
    assert not m.is_active()

def test_keyboard_repeat(monkeypatch):
    from src.screen_overlay import GlobalShiftDragHook
    from pynput import keyboard, mouse
    class Fake:
        def __init__(self,**kw):
            self.kw=kw
        def start(self):
            pass
    monkeypatch.setattr(keyboard,"Listener",Fake)
    monkeypatch.setattr(mouse,"Listener",Fake)
    hook=GlobalShiftDragHook()
    events=[]
    hook.voice_typing_triggered.connect(lambda:events.append("press"))
    hook.typing_released.connect(lambda:events.append("release"))
    hook.typing_cancel.connect(lambda:events.append("cancel"))
    assert hook.start()
    send=hook._kb_listener.kw
    k=keyboard.Key
    for key in [k.ctrl,k.shift,k.space,k.space,k.space]:
        send["on_press"](key)
    send["on_release"](k.space)
    send["on_press"](k.space)
    send["on_release"](k.space)
    send["on_press"](k.esc)
    assert events==["press","release","press","release","cancel"]

def test_pause_while_slow():
    m=VoiceTypingManager(AppSettings())
    s=m.session=Session(AppSettings())
    entered,release=threading.Event(),threading.Event()
    def slow(*args):
        entered.set()
        release.wait(1)
        return "discard stale speech"
    s._transcribe_pcm=slow
    s.enqueue([SPEECH])
    t=threading.Thread(target=s.consume)
    t.start()
    assert entered.wait(1)
    m.pause()
    m.pause()
    release.set()
    s.done.set()
    t.join(2)
    assert list(s.events.queue)==[("end","")]

def test_hold_modifiers(monkeypatch):
    from src import main
    from types import SimpleNamespace
    m=VoiceTypingManager(AppSettings())
    s=m.session=Session(AppSettings(),hold=True)
    s.events.put(("text","after release"))
    s.events.put(("end",""))
    typed=[]
    m.text_ready.connect(typed.append)
    m.finish()
    bar=SimpleNamespace(status=SimpleNamespace(setText=lambda *_:None),update_state=lambda s:None)
    fake=SimpleNamespace(_voice_typing=m,_locked=False,_target=(1,2),_mic_bar=bar)
    monkeypatch.setattr(main.dictation_ui,"focus",lambda:(1,2))
    monkeypatch.setattr(main.dictation_ui,"modifiers",lambda:True)
    main.DesktopPetApp._typing_tick(fake)
    assert not typed
    monkeypatch.setattr(main.dictation_ui,"modifiers",lambda:False)
    main.DesktopPetApp._typing_tick(fake)
    assert typed==["after release"] and not m.is_active()

def test_offline_stays_local(monkeypatch):
    from src import local_stt
    s=Session(AppSettings(api_key="test",voice_typing_mode="Fast Offline (0 API)"))
    monkeypatch.setattr(local_stt,"is_available",lambda:False)
    monkeypatch.setattr(s,"_transcribe_wav_gemini",lambda *_:pytest.fail("offline called cloud"))
    with pytest.raises(RuntimeError):
        s._transcribe_pcm(SPEECH)

def test_unicode_events(monkeypatch):
    from src import dictation_ui as ui
    if not hasattr(ui.ct,"windll"):
        pytest.skip("Windows only")
    sent=[]
    def fake_send(n,batch,size):
        sent.extend(k.data.key.scan for k in batch if k.data.key.flags==4)
        return n
    monkeypatch.setattr(ui.ct.windll.user32,"SendInput",fake_send)
    monkeypatch.setattr(ui,"focus",lambda:(10,20))
    monkeypatch.setattr(ui,"modifiers",lambda:False)
    assert not ui.insert("wrong",(11,20))
    assert ui.insert("abc हिन्दी 🌟",(10,20))
    assert b"".join(u.to_bytes(2,"little") for u in sent).decode("utf-16-le")=="abc हिन्दी 🌟"
