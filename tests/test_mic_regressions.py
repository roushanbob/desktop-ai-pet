"""Offline listening, turn lifecycle, device selection and privacy regressions."""
import os
os.environ["QT_QPA_PLATFORM"] = "offscreen"
import asyncio
import time
from types import SimpleNamespace as NS
from unittest.mock import Mock, MagicMock
import numpy as np
import pytest
from src import audio_quality as aq, compat, gemini_live as live, main
from src.config import AppSettings
from src.voice_latency import HybridVad
from src.screen_overlay import CaptureBundle


@pytest.fixture(autouse=True)
def isolated(monkeypatch, tmp_path):
    monkeypatch.setenv("APPDATA", str(tmp_path))
    monkeypatch.setenv("HOME", str(tmp_path))
    monkeypatch.setattr(compat, "client_for", Mock(side_effect=AssertionError("offline")))
    monkeypatch.setattr(aq, "devices", lambda: [])
    app = main.QApplication.instance() or main.QApplication([])
    yield app


def test_normal_settings_roundtrip():
    old = AppSettings(barge_in_enabled=True, full_duplex=False, hybrid_vad=False,
                      mic_floor=55, speaker_eq="Warm", voice_speed=90)
    dialog = main.SettingsDialog(old)
    try:
        new = dialog.build_updated_settings()
        for key in ("full_duplex","mic_floor","speaker_eq","voice_speed","hybrid_vad"):
            assert getattr(new,key)==getattr(old,key)
    finally:
        dialog.close()


def test_chat_label_and_text_completion():
    chat = main.ChatPopup("Test", False)
    owner = NS(_pet=Mock(), _chat=chat, voice_status=Mock(), busy=False, _locked=False)
    try:
        for state in ("thinking", "speaking", "listening"):
            main.DesktopPetApp.voice_state(owner, state)

            assert {"thinking":"Connecting","speaking":"Speaking","listening":"Listening"}[state] in chat._status_pill.text()
        main.DesktopPetApp.finished(owner)

        assert "Listening" in chat._status_pill.text() and chat._voice_btn.objectName()=="VoiceBtnActive"
    finally:
        chat.close()


def test_quota_status(monkeypatch):
    m = live.GeminiLiveManager(AppSettings(api_key="dummy"))
    monkeypatch.setattr(compat, "candidates", lambda *_: ["fake"])
    history, errors = [], []
    m.state_changed.connect(history.append)
    m.error_occurred.connect(errors.append)
    async def refuse(model):
        m.state_changed.emit("thinking")
        raise RuntimeError("429")
    m._live_session_main = refuse
    m._run_async_thread()

    assert history == ["thinking","idle"] and errors and not m.is_active()


def test_clear_mid_turn():
    memory = Mock()
    m = live.GeminiLiveManager(AppSettings(), memory_engine=memory)
    m._live_user_buf.append("Before clear")
    live.GeminiTextClient(AppSettings(),memory_engine=memory).clear_history()
    m.clear_history()
    m._flush_live_transcripts()
    memory.clear_conversations.assert_called_once()

    memory.record_turn.assert_not_called()


def test_hybrid_timing():
    for mode,pause,expected in [("Auto",250,260),("Auto",320,320),("Auto",500,500),
                                ("Auto",501,520),("Auto",800,800),("Noisy Room",320,320)]:
        v = HybridVad(AppSettings(audio_mode=mode,voice_pause_ms=pause))
        for _ in range(5):
            assert not v.push(NS(prob=.95,active=True,detector=True),320)
        t = next(i*20 for i in range(1,80) if v.push(NS(prob=0,active=False,detector=True),320))

        assert t == expected


def test_soft_tail(monkeypatch):
    # Controlled probabilities demonstrate conflicting criteria, not real word recognition.
    monkeypatch.setattr(aq,"WebRtc",lambda *_: NS(process=lambda b:b))
    monkeypatch.setattr(aq,"SpeechDetector",lambda: lambda _: .9)
    s = AppSettings()
    c, v = aq.Cleaner(s), HybridVad(s)
    frame = aq.pcm(130*np.sin(2*np.pi*500*np.arange(320)/16000))
    for _ in range(5):
        c.process(frame)
        assert not v.push(c,320)
    c.detector = lambda _: .10
    flags = []
    for _ in range(10):
        c.process(frame)
        assert c.active and c.onset > 0
        flags.append(v.push(c,320))

    assert not any(flags)
    c.detector=lambda _:0.
    for i in range(16):
        c.process(bytes(640))
        assert v.push(c,320) == (i==15)


def test_duplicate_labels(monkeypatch):
    monkeypatch.setattr(aq,"devices",lambda:[(2,"USB Mic - host"),(6,"USB Mic - host")])
    dialog = main.SettingsDialog(AppSettings())
    try:
        dialog.audio.device.setCurrentIndex(2)
        device = aq.microphone(dialog.build_updated_settings())

        assert device == 6
        with pytest.raises(RuntimeError):
            aq.microphone(AppSettings(mic_name="USB Mic - host"))
    finally:
        dialog.close()


def test_image_buffer_then_one_turn_auto_stop_with_interruption(monkeypatch):
    api, session = MagicMock(), MagicMock()
    api.aio.__aenter__.return_value = api.aio
    api.aio.live.connect.return_value.__aenter__.return_value = session
    monkeypatch.setattr(compat, "client_for", lambda *_:api)
    callbacks, sent, closed = [], [], []
    class FakeStream:
        def __init__(self, factory, **kw):
            self.cb = kw.get("callback")
        def __enter__(self):
            if self.cb:
                callbacks.append(self.cb)
            return self
        def write(self, block): pass
        def abort(self): pass
        def __exit__(self,*a):
            if self.cb:
                closed.append(True)
    monkeypatch.setattr(live, "Stream", FakeStream)
    c = NS(echo=None,active=True,sensitivity=1.,apm=True,detector=True,prob=.96,
           raw_level=1500,process=lambda b:b)
    monkeypatch.setattr(aq, "Cleaner", lambda *_: c)
    s = AppSettings(api_key="dummy",voice_one_turn=True, audio_mode="Headphones")
    m = live.GeminiLiveManager(s)
    m._pending_initial_bundle = CaptureBundle(b"mock",b"",(0,0),"underline",1)
    observed = []
    async def send(**kwargs):
        if "audio" in kwargs:
            sent.append(kwargs["audio"].data[0])
    image_finished = asyncio.Event()
    async def send_image(**kwargs):
        for _ in range(5):
            callbacks[0](bytes([1])*640,320,None,None)
            await asyncio.sleep(.02)
        image_finished.set()
    async def receive():
        await image_finished.wait()
        await asyncio.sleep(.05)
        callbacks[0](bytes([2])*640,320,None,None)
        await asyncio.sleep(.04)
        observed.append(sent.copy())
        # Simulate server turn completion arriving before local playback ends.
        m._speaker_active_until = time.monotonic()+.6
        yield NS(server_content=NS(turn_complete=True))
        for _ in range(3):
            callbacks[0](bytes([3])*640,320,None,None)
            await asyncio.sleep(.02)
        observed.append(sent.copy())
        # No second server event and no explicit stop. The first reply must close the stream.
        await asyncio.Event().wait()
    session.send_client_content,session.send_realtime_input,session.receive = send_image,send,receive
    async def run():
        await asyncio.wait_for(m._live_session_main("fake"),30)
    asyncio.run(run())

    assert observed == [[1]*5+[2]]*2 and closed == [True]
    assert sent == [1]*5 + [2] and not m._stop_event.is_set()

def test_profile_migration(tmp_path):
    from src.config import load_settings
    import json
    (tmp_path/"settings.json").write_text(json.dumps(dict(voice_controls_version=4,voice_pause_ms=800)))
    s=load_settings(tmp_path)

    assert s.voice_pause_ms==800


def test_warmup_thread(monkeypatch):
    import threading
    from src import voice_latency
    ids=[]
    def create(profile):
        ids.append(threading.get_ident())
        return None, None
    monkeypatch.setattr(voice_latency, "make_processors", create)
    async def run():
        current = threading.get_ident()
        await asyncio.create_task(voice_latency.VoiceWarmup().take(AppSettings()))

        assert len(ids)==1 and ids[0]!=current
    asyncio.run(run())


def test_silent_packets(monkeypatch):
    api, session=MagicMock(),MagicMock()
    api.aio.__aenter__.return_value=api.aio
    api.aio.live.connect.return_value.__aenter__.return_value=session
    monkeypatch.setattr(compat,"client_for",lambda *_:api)
    callbacks, packets, states, statuses, recovery=[],[],[],[],[]
    class SilentStream:
        def __init__(self,factory,**kw):
            if kw.get("callback"):
                callbacks.append(kw["callback"])
        def __enter__(self): return self
        def __exit__(self,*a): pass
        def recover(self): recovery.append(True)
        def write(self,data): pass
    monkeypatch.setattr(live,"Stream",SilentStream)
    m=live.GeminiLiveManager(AppSettings(api_key="dummy"))
    m.state_changed.connect(states.append)
    m.status_message.connect(statuses.append)
    async def send(**kw):
        packets.append(kw["audio"].data)
    async def receive():
        assert "listening" not in states
        for _ in range(140):
            callbacks[0](bytes(640),320,None,None)
            await asyncio.sleep(.02)
        assert states[-1] == "silent"
        callbacks[0](bytes([1,0])*320,320,None,None)
        for _ in range(100):
            if states[-1]=="listening":
                break
            await asyncio.sleep(.005)
        m.stop_session()
        if False:
            yield
    session.receive=receive
    session.send_realtime_input=send
    async def run():
        await asyncio.wait_for(m._live_session_main("fake"),30)
    asyncio.run(run())

    assert len(packets)>125 and not any(b"".join(packets[:-1]))
    assert states[-2:]==["silent","listening"] and not recovery
    assert states.index("starting") < states.index("listening")


def test_live_screen_postcheck(monkeypatch):
    # A dummy background window becomes visible during the mocked grab.
    import mss
    from src import screen_overlay as screen
    visible = []
    class Screens:
        monitors=[dict(left=0,top=0,width=320,height=200)]*2
        def __enter__(self): return self
        def __exit__(self,*args): pass
        def grab(self,mon):
            visible.append(True)
            return NS(size=(320,200),rgb=bytes(320*200*3))
    monkeypatch.setattr(mss,"mss",Screens)
    monkeypatch.setattr(screen,"get_physical_cursor_pos",lambda:(1,1))
    monkeypatch.setattr(screen,"_active_window_title",lambda:"Notes")
    monkeypatch.setattr(screen,"blocked_on_monitor",lambda *_:bool(visible))
    result=screen.capture_live_frame("blocked")

    assert visible and result is None


def test_output_only_never_opens_input(monkeypatch):
    from google.genai import types
    api,session = MagicMock(),MagicMock()
    api.aio.__aenter__.return_value=api.aio
    api.aio.live.connect.return_value.__aenter__.return_value=session
    monkeypatch.setattr(compat,"client_for",lambda *_:api)
    opened=[]
    class Output:
        def __init__(self,factory,**kw):
            opened.append(kw.get("playback",False))
        def __enter__(self): return self
        def write(self,block): pass
        def __exit__(self,*exc): pass
    monkeypatch.setattr(live,"Stream",Output)
    m=live.GeminiLiveManager(AppSettings(api_key="dummy"))
    m._output_only=True
    m._pending_initial_bundle=CaptureBundle(b"fake",b"",(0,0),"underline",17)
    m.set_live_screen_enabled(True)
    screen=Mock(side_effect=AssertionError("no live frames"))
    monkeypatch.setattr(live,"capture_live_frame",screen)
    states=[]
    m.state_changed.connect(states.append)
    delivered=asyncio.Event()
    async def image(**kwargs):
        delivered.set()
    async def receive():
        await delivered.wait()
        yield NS(server_content=NS(turn_complete=True))
        await asyncio.sleep(15)
    session.send_client_content=image
    session.receive=receive
    async def run():
        await asyncio.wait_for(m._live_session_main("fake"),10)
    asyncio.run(run())
    assert opened == [True] and delivered.is_set()
    assert "listening" not in states
    screen.assert_not_called()
    session.send_realtime_input.assert_not_called()


def test_fresh_catalog_after_defaults(monkeypatch):
    s=AppSettings(api_key="dummy")
    m=live.GeminiLiveManager(s)
    monkeypatch.setattr(compat,"candidates",lambda *_:live.DEFAULT_LIVE_MODELS)
    monkeypatch.setattr(compat,"discover",lambda *_:compat.Catalog(("gemini-other-live",),()))
    assert list(m._models_for_session()) == [*live.DEFAULT_LIVE_MODELS,"gemini-other-live"]


def test_no_restart_from_delayed_highlight():
    m=live.GeminiLiveManager(AppSettings(api_key="dummy"))
    m.start_session=Mock()
    m.stop_session()
    m.send_screen_bundle(CaptureBundle(b"dummy",b"",(0,0),"underline"))
    m.start_session.assert_not_called()


def test_cold_handshake_failure_joins_warmup(monkeypatch):
    from google.genai import types
    api=MagicMock()
    api.aio.__aenter__.return_value=api.aio
    entered=asyncio.Event()
    cleaned=[]
    async def fail(*args,**kwargs):
        await entered.wait()
        raise RuntimeError("handshake")
    api.aio.live.connect.return_value.__aenter__.side_effect=fail
    monkeypatch.setattr(compat,"client_for",lambda *_:api)
    m=live.GeminiLiveManager(AppSettings(api_key="dummy"))
    async def prepare(settings):
        try:
            entered.set()
            await asyncio.sleep(20)
        finally:
            cleaned.append(True)
    monkeypatch.setattr(m._warmup,"take",prepare)
    async def run():
        with pytest.raises(RuntimeError, match="handshake"):
            await asyncio.wait_for(m._live_session_main("fake"),5)
        assert cleaned == [True]
    asyncio.run(run())


def test_clear_invalidates_delayed_transcript():
    m=live.GeminiLiveManager(AppSettings())
    received=[]
    m.user_transcript.connect(received.append)
    previous=m._history_epoch
    m.clear_history()
    m._deliver_transcript(previous,"user","old")
    assert not received
    m._deliver_transcript(m._history_epoch,"user","new")
    assert received==["new"]


def test_manual_restart_uses_fresh_audio_and_releases_threads(monkeypatch):
    import threading
    from google.genai import types
    monkeypatch.setattr(compat,"candidates",lambda *_:["fake"])
    m=live.GeminiLiveManager(AppSettings(api_key="dummy"))
    delivered=threading.Event()
    starts, closes, seen=[],[],[]
    class Device:
        def __init__(self, factory, **options):
            self.cb=options.get("callback")
        def __enter__(self):
            if self.cb:
                starts.append(self.cb)
                self.cb(bytes([len(starts)])*640,320,None,None)
            return self
        def __exit__(self,*a):
            if self.cb:
                closes.append(self.cb)
    monkeypatch.setattr(live,"Stream",Device)
    monkeypatch.setattr(aq,"Cleaner",lambda *_: NS(echo=None,active=False,apm=True,detector=True,
                                                 prob=0,process=lambda b:b))
    async def receive():
        await asyncio.Event().wait()
        if False:
            yield
    async def send(**kw):
        seen.append(kw["audio"].data[0])
        delivered.set()
    def fake_api(_):
        api,session=MagicMock(),MagicMock()
        api.aio.__aenter__.return_value=api.aio
        api.aio.live.connect.return_value.__aenter__.return_value=session
        session.send_realtime_input=send
        session.receive=receive
        return api
    monkeypatch.setattr(compat,"client_for",fake_api)
    for index in range(3):
        delivered.clear()
        m.start_session()
        try:
            assert delivered.wait(4)
            if index:
                starts[0](bytes([99])*640,320,None,None)
        finally:
            m.stop_session(wait=True)
        assert not m.is_active()
        assert not any(t.name=="LiveSpeaker" for t in threading.enumerate())
    assert starts==closes and seen==[1,2,3]
