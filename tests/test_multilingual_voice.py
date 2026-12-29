"""No API keys or mic. Exercise real transcript routing and the Qt chat."""
import asyncio
import threading
from types import SimpleNamespace as NS
from unittest.mock import MagicMock, Mock
import pytest
from src import main, speech_text as st
from src import audio_quality, gemini_live
from src.chat_popup import _MessageBubble
from src.config import AppSettings
from src.language_engine import detect_language, LanguageTracker


@pytest.fixture
def pet(monkeypatch):
    monkeypatch.setattr(main,"load_settings",lambda: AppSettings(api_key="dummy"))
    monkeypatch.setattr(main,"save_settings",lambda *_: None)
    app=main.QApplication.instance() or main.QApplication([])
    owner=main.DesktopPetApp(app)
    yield owner
    owner.shutdown()
    app.processEvents()


def history(pet):
    layout=pet._chat._msg_layout
    bubbles=[layout.itemAt(i).widget().findChild(_MessageBubble)
             for i in range(1,layout.count()-1)]
    return [(b._role,b._raw_text) for b in bubbles]


@pytest.mark.parametrize("text,lang",[
    ("आज मौसम कैसा है?", "hindi"), ("मेरा नाम Rahul है।","hindi"),
    ("मेरा internet slow है","hinglish"), ("हेलो, meeting कब है?", "hinglish"),
    ("Mujhe email bhej do","hinglish"), ("मुझे कल मीटिंग के लिए याद दिलाना।","hinglish"),
    ("Hello, what time is it?", "english"), ("Show the main menu", "english"),
    ("I like this band","english"), ("Set a timer for 10 minutes","english"),
    ("WiFi band kar do","hinglish"), ("esme check kro kya problem hai","hinglish"),
])
def test_mirror(text,lang):
    assert detect_language(text)==lang


def test_reply_rule_changes_on_each_turn():
    t=LanguageTracker()
    for text,lang in [("अब कितने बजे हैं?","hindi"),("What time is it?","english"),
                      ("Mera mic check karo","hinglish"),("Reply in Hindi","hindi"),
                      ("अंग्रेजी में बोलो","english"), ("मेरा नाम क्या है?","hindi")]:
        assert t.observe(text)==lang
        assert t.effective_language()==lang
    assert st.reply_language("मुझे समझाओ","English")=="english"
    assert st.display("मुझे समझाओ")=="मुझे समझाओ"
    assert st.display("मेरा internet slow है")=="mera internet slow hai"


def test_live_one_message_for_revisions_and_interleaving(pet):
    for text in ["आज ", "आज का ", "मौ", "सम "]:
        pet.live.user_transcript.emit(text)
    assert history(pet)==[("user","आज का मौसम")]
    pet.live.assistant_transcript.emit("धूप ")
    pet.live.user_transcript.emit("कैसा है?")
    pet.live.assistant_transcript.emit("है।")
    pet.live.turn_finished.emit()
    pet.live.assistant_transcript.emit("It is sunny.")
    pet.live.user_transcript.emit("What is the weather?")
    pet.live.turn_finished.emit()
    pet.live.user_transcript.emit("Mera internet ")
    pet.live.user_transcript.emit("slow hai")
    pet.live.assistant_transcript.emit("ठीक है।")
    pet.live.turn_finished.emit()
    assert history(pet)==[("user","आज का मौसम कैसा है?"),("assistant","धूप है।"),
        ("user","What is the weather?"),("assistant","It is sunny."),
        ("user","Mera internet slow hai"),("assistant","theek hai.")]


def test_clear_during_voice(pet):
    pet.live.user_transcript.emit("Old question")
    pet._chat._on_clear_clicked()
    pet.live.user_transcript.emit("Use <tag> and * literally")
    pet.live.turn_finished.emit()
    assert history(pet)==[("user","Use <tag> and * literally")]


def test_actual_live_interrupt_moves_new_question_to_new_bubble(monkeypatch,pet):
    from google.genai import types
    class Stream:
        def __init__(self,*a,**kwargs): pass
        def __enter__(self): return self
        def __exit__(self,*a): pass
        def abort(self): pass
    monkeypatch.setattr(gemini_live,"Stream",Stream)
    monkeypatch.setattr(audio_quality,"Cleaner",lambda *_:NS(apm=True, detector=True,active=False))
    api=MagicMock()
    session=MagicMock()
    api.aio.__aenter__.return_value=api.aio
    api.aio.live.connect.return_value.__aenter__.return_value=session
    monkeypatch.setattr(gemini_live.compat,"client_for",lambda _:api)
    async def receive():
        for item in [NS(input_transcription=NS(text="कितने ")),
                     NS(input_transcription=NS(text="बजे हैं?")),
                     NS(output_transcription=NS(text="अभी")),
                     NS(interrupted=True,input_transcription=NS(text="Stop")),
                     NS(input_transcription=NS(text=" now.")),
                     NS(output_transcription=NS(text="OK."),turn_complete=True)]:
            yield NS(server_content=item)
        pet.live.stop_session()
    session.receive=receive
    async def run():
        await asyncio.wait_for(pet.live._live_session_main("gemini-test"),3)
    asyncio.run(run())
    assert history(pet)==[("user","कितने बजे हैं?"),("assistant","अभी"),
                          ("user","Stop now."),("assistant","OK.")]
    assert not pet.live._live_user_buf


def test_keep_deliberate_repetitions_and_split_words():
    assert st.joined(["no ", "no ", "no!"]) == "no no no!"
    assert st.joined(["inter","net", " is ", "slow"]) == "internet is slow"
    assert st.joined(["आज", "आज का", "आज का मौसम"]) == "आज का मौसम"
    assert st.display("कृपया internet check करो।") == "kripya internet check karo."
