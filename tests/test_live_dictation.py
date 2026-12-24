from types import SimpleNamespace
import sys
import pytest
from src import voice_typing as vt, dictation_edits as edits, local_stt
from src.config import AppSettings


@pytest.mark.parametrize("said,expected",[
    ("translate karke likho","translate:English"),
    ("Hindi mein translate karke likho","translate:Hindi"),
    ("translation band karo","translate:off"),
    ("Translate into English.","translate:English"),
    ("ट्रांसलेट करके लिखो","translate:English"),
    ("ye hata do","remove_phrase"),
    ("ye sentence hata do","delete_sentence"),
    ("pichli line hata do","delete_line"),
    ("pichla word hata do","delete_word"),
    ("sab hata do","clear_all"),
    ("meeting mat hata do",None),
    ("mujhe translate karke likho bolna hai",None)])
def test_commands(said,expected):
    assert vt.parse_dictation_action(said)==expected


@pytest.mark.parametrize("text,said,want",[
    ("kal meeting kal hai","kal ki jagah aaj likho","kal meeting aaj hai"),
    ("aaj meeting hai","meeting hata do","aaj hai"),
    ("kal aana","replace kal with aaj","aaj aana"),
    ("कल बैठक है","कल की जगह आज लिखो","आज बैठक है"),
    ("one two","pichla word hata do","one "),
    ("Hello. Second line!","ye sentence hata do","Hello."),
    ("one\ntwo","pichli line hata do","one\n")])
def test_edits(text,said,want):
    old,new=edits.change(text,vt.parse_dictation_action(said),"")
    assert text.endswith(old) and text[:-len(old)]+new==want
    assert edits.change("meetinghouse",vt.parse_dictation_action("meeting hata do"),"") is None


def test_translation_toggle_and_no_execution(monkeypatch):
    session=vt.Session(AppSettings(voice_typing_mode="Fast Offline (0 API)"))
    words=iter(["translate karke likho","kal milna","translation band karo","haan haan matlab kal hi"])
    for _ in range(4):
        session.enqueue([b"\x01\x02"*1600])
    session.done.set()
    session._transcribe_pcm=lambda *_:next(words)
    def translate(*a,**kw):
        assert kw["translate"]
        return "send it"
    monkeypatch.setattr(local_stt,"transcribe_pcm16",translate)
    session.consume()
    assert list(session.events.queue)==[("status","Translation English"),("text","send it"),
        ("status","Translation off"),("text","haan haan matlab kal hi"),("end","")]


def test_local_translate_task(monkeypatch):
    calls=[]
    def transcribe(audio,**kwargs):
        calls.append(kwargs)
        return [SimpleNamespace(text="test")],None
    monkeypatch.setattr(local_stt,"_load_model",lambda:SimpleNamespace(transcribe=transcribe))
    assert local_stt.transcribe_pcm16(b"\x00\x10"*4000,translate=True,hint_prompt="")=="test"
    assert calls[0]["task"]=="translate"


def test_draft_stream_no_duplicate(monkeypatch):
    from src import main
    m=vt.VoiceTypingManager(AppSettings())
    session=m.session=vt.Session(AppSettings())
    field=[""]
    def revise(target,old,new,**kw):
        assert field[0].endswith(old)
        field[0]=field[0][:len(field[0])-len(old)]+new
        return True
    monkeypatch.setattr(main.dictation_ui,"revise",revise)
    pet=SimpleNamespace(_draft="",_typed="",_locked=False,_target=(1,2))
    m.draft_ready.connect(lambda v:main.DesktopPetApp._on_typing_draft(pet,v))
    m.text_ready.connect(lambda v:main.DesktopPetApp._on_voice_typing_text(pet,v))
    words=iter(["kal","kal mil","kal milte hain"])
    monkeypatch.setattr(local_stt,"transcribe_pcm16",lambda *a,**kw:next(words))
    for expected in ("kal","kal mil","kal milte hain"):
        session.draft(0,b"pcm")
        m.poll()
        assert field[0]==expected
    session.events.put(("text","kal milte hain"))
    m.poll()
    assert field[0]==pet._typed=="kal milte hain" and not pet._draft


def test_stale_and_command_drafts(monkeypatch):
    session=vt.Session(AppSettings())
    monkeypatch.setattr(local_stt,"transcribe_pcm16",lambda *a,**kw:"meeting hata do")
    session.draft(0,b"pcm")
    assert session.events.empty()
    session.epoch=2
    session.draft(1,b"pcm")
    assert session.events.empty()


def test_native_guard(monkeypatch):
    from src import dictation_ui as ui
    ct=ui.ct
    field=["seed "]
    selection=[5,5]
    def send(hwnd,msg,wp,lp,flags,delay,out):
        x,y=wp.value,lp.value
        if msg==0xB0:
            ui.w.DWORD.from_address(x).value=selection[0]
            ui.w.DWORD.from_address(y).value=selection[1]
        elif msg==0xE:
            out._obj.value=len(field[0])
        elif msg==0xD:
            ct.memmove(y,ct.create_unicode_buffer(field[0]),(len(field[0])+1)*ct.sizeof(ct.c_wchar))
        elif msg==0xB1:
            selection[:]=[x,y]
        elif msg==0xC2:
            a,b=selection
            new=ct.wstring_at(y)
            field[0]=field[0][:a]+new+field[0][b:]
            selection[:]=[a+len(new)]*2
        return 1
    monkeypatch.setattr(ct,"windll",SimpleNamespace(user32=SimpleNamespace(SendMessageTimeoutW=send)),raising=False)
    monkeypatch.setitem(sys.modules,"win32gui",SimpleNamespace(GetClassName=lambda h:"Edit",GetWindowLong=lambda *a:0))
    target=(1,2)
    monkeypatch.setattr(ui,"focus",lambda:target)
    monkeypatch.setattr(ui,"modifiers",lambda:False)
    assert ui.revise(target,"","hi",temporary=True)
    assert ui.revise(target,"hi","hello")
    assert not ui.revise(target,"other","bad")
    assert not ui.revise((3,4),"hello","bad")
    assert field[0]=="seed hello"


def test_translation_online(monkeypatch):
    from src import compat
    from unittest.mock import MagicMock
    fake=MagicMock()
    send=fake.__enter__.return_value.models.generate_content
    send.return_value.text="कल मिलते हैं"
    monkeypatch.setattr(compat,"client_for",lambda *a,**kw:fake)
    monkeypatch.setattr(compat,"candidates",lambda *_:["fake-model"])
    value=edits.translate(AppSettings(api_key="test"),"See you tomorrow","Hindi",b"",lambda:False)
    assert value=="कल मिलते हैं" and send.call_args.kwargs["contents"]=="See you tomorrow"
    assert "Hindi" in send.call_args.kwargs["config"].system_instruction


def test_translate_draft(monkeypatch):
    s=vt.Session(AppSettings(voice_typing_mode="Fast Offline (0 API)"))
    s.translation="English"
    monkeypatch.setattr(local_stt,"transcribe_pcm16",lambda *a,**kw:"tomorrow" if kw.get("translate") else "kal")
    s.draft(0,b"pcm")
    assert s.events.get_nowait()==("draft",(0,"tomorrow"))
    assert edits.change("first phrase second phrase","delete_sentence","second phrase")==("second phrase","")
