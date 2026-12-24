"""Hinglish transcripts, interruption handling and local speech routing."""
from datetime import datetime
from types import SimpleNamespace
from unittest.mock import Mock
import time
import pytest
from src import daily, pc_control, local_stt, voice_typing as vt
from src.config import AppSettings, load_settings, save_settings
from src.audio_quality import end_pause

@pytest.mark.parametrize("spoken,kind,value",[
    ("क्रोम खोल दो भाई","open_app","chrome"),
    ("Bhai Chrome chala na","open_app","chrome"),
    ("Chrome खोल देना","open_app","chrome"),
    ("आवाज़ थोड़ी कम करो","volume","down"),
    ("Awas tori kam karo.","volume","down"),
    ("वॉल्यूम तीस परसेंट कर दो","volume","30"),
    ("वॉल्यूम ३० प्रतिशत","volume","30"),
    ("volume tees percent karo","volume","30"),
    ("set volume to thirty percent","volume","30"),
    ("brightness pachaas karo","brightness","50"),
    ("टाइप करो Hello Bhai!","type_text","Hello Bhai!"),
])
def test_spoken(spoken,kind,value):
    a, = pc_control.parse_pc_commands(spoken)
    assert (a.kind,a.target)==(kind,value)

@pytest.mark.parametrize("spoken",["क्रोम मत खोलो","Chrome na kholo","वाईफाई बंद मत करो",
    "volume tees percent mat karo","आवाज़ कम कैसे करो","Chrome खोलना नहीं"])
def test_negative(spoken):
    assert not pc_control.parse_pc_commands(spoken)

@pytest.mark.parametrize("spoken,expected",[
    ("दो मिनट रुकना",("starttimer","120")),
    ("aadhe ghante ka timer",("starttimer","1800")),
    ("पाँच मिनट का टाइमर लगाओ",("starttimer","300")),
    ("dedh ghante baad chai yaad dilana",("remind","2026-02-02 12:30 chai")),
    ("कल सुबह साढ़े सात बजे मीटिंग की याद दिलाना",("remind","2026-02-03 07:30 मीटिंग")),
    ("shaam sava chhe baje call yaad dilana",("remind","2026-02-02 18:15 call")),
    ("kal shaam paune saat baje Walk yaad dilana",("remind","2026-02-03 18:45 Walk")),
])
def test_spoken_time(spoken,expected):
    assert daily.parse(spoken,datetime(2026,2,2,11))==expected

@pytest.mark.parametrize("spoken,action",[
    ("नयी लाइन","newline"),("नया लाइन","newline"),("पिछला शब्द हटाओ","delete_word"),
    ("typing rok do","stop"),("last word delete karo","delete_word"),("last line hatao","delete_line"),
    ("hinglish me likho","Roman Hindi"),("continue karo","resume"),("dobara likho","repeat"),
    ("cancel karo","cancel"),("Chrome kholo",None),("send karo mat likhna",None)])
def test_edits(spoken,action):
    assert vt.parse_dictation_action(spoken)==action

@pytest.mark.parametrize("spoken,expected",[
    ("आज मैं ऑफिस जा रहा हूँ।","aaj main office ja raha hoon."),
    ("मुझे WhatsApp पर मैसेज भेजना है।","mujhe WhatsApp par message bhejna hai."),
    ("hello bhai kaise ho question mark nayi line kal college aa rahe ho question mark",
     "Hello, bhai kaise ho?\nkal college aa rahe ho?"),
    ("rahul at the rate gmail dot com","rahul@gmail.com"),
    ("500 rupees","₹500"),("तीस प्रतिशत","30%"),("Chrome kholo","Chrome kholo"),
])
def test_format(spoken,expected):
    assert vt.format_phrase(spoken,AppSettings(),"")==expected
    assert vt.format_phrase(spoken,AppSettings(voice_typing_mode="Raw Exact"),"")==spoken

def test_cloud_pause(monkeypatch):
    s=vt.Session(AppSettings(api_key="test"))
    s.voice_pause=True
    monkeypatch.setattr(s,"_transcribe_wav_gemini",lambda *_:pytest.fail("cloud attempt"))
    monkeypatch.setattr(local_stt,"_model_instance",None)
    assert s._transcribe_pcm(b"clip")==""
    monkeypatch.setattr(local_stt,"_model_instance",object())
    monkeypatch.setattr(local_stt,"transcribe_pcm16",lambda *args,**kw:"continue karo")
    assert s._transcribe_pcm(b"clip")=="continue karo"

def session_with(words):
    m=vt.VoiceTypingManager(AppSettings())
    s=m.session=vt.Session(AppSettings())
    phrases=iter(words)
    s._transcribe_pcm=lambda *_: next(phrases)
    for _ in words:
        s.enqueue([b"\x01\x10"*800])
    s.done.set()
    s.consume()
    return m,s

@pytest.mark.parametrize("spoken,expected",[("send karo","enter"),("clear all","clear_all"),("सब डिलीट करो","clear_all")])
def test_confirm_once(spoken,expected):
    m,s=session_with([spoken,"ignored"])
    actions=[]
    m.action_ready.connect(lambda *_:pytest.fail("unapproved shortcut"))
    m.approved.connect(actions.append)
    m.poll()
    m.poll()
    assert not actions and s.pending_action==expected and s.finish.is_set()
    m.approve()
    m.approve()
    assert actions==[expected] and not m.is_active()

def test_expiry():
    m,s=session_with(["send karo"])
    called=Mock()
    m.approved.connect(called)
    m.poll()
    s.confirm_until=time.monotonic()-1
    m.poll()
    m.approve()
    called.assert_not_called()
    assert not m.is_active()

def test_cancel_pending():
    m,s=session_with(["hello","cancel karo"])
    assert list(s.events.queue)==[("end","")]

def test_uncertain_chunk(monkeypatch):
    parts=[SimpleNamespace(text="Chrome"), SimpleNamespace(text="mat",avg_logprob=-1.6),SimpleNamespace(text="kholo")]
    fake=Mock()
    fake.transcribe.return_value=(parts,None)
    monkeypatch.setattr(local_stt,"_model_instance",fake)
    assert local_stt.transcribe_pcm16(bytes(32000))==""
    fake.transcribe.assert_not_called()
    assert local_stt.transcribe_pcm16(b"\x04\x10"*16000)==""
    fake.transcribe.assert_called_once()

def test_model_and_timing(tmp_path,monkeypatch):
    assert AppSettings().offline_model=="tiny" and not AppSettings().wake_word_enabled
    save_settings(AppSettings(offline_model="base"),tmp_path)
    monkeypatch.setattr(local_stt,"DEFAULT_WHISPER_MODEL","tiny")
    monkeypatch.setattr(local_stt,"_model_instance",None)
    local_stt.configure(load_settings(tmp_path).offline_model)
    assert local_stt.DEFAULT_WHISPER_MODEL=="base"
    local_stt.configure("unknown")
    assert local_stt.DEFAULT_WHISPER_MODEL=="tiny"
    assert end_pause(3,True)>end_pause(3)>end_pause(9)
    assert end_pause(2,command=True)>end_pause(7,command=True)
