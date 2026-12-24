"""Daily PC command regressions. Windows input and file launches are simulated."""
import sys
import threading
from types import SimpleNamespace
from unittest.mock import Mock

import pytest
from src import pc_control as pc, pc_plus, pc_targets as targets, pc_ai_planner as planner
from src.config import AppSettings


@pytest.mark.parametrize("question", [
    "Close tab ka matlab batao", "WiFi off karne se kya hoga", "Bluetooth off hai",
    "volume up button kharab hai", "screenshot lene ka shortcut batao", "shutdown ka shortcut batao",
    "wifi off ho gaya", "Chrome kholo?", "chrome mat kholo", "why is bluetooth off",
    "tab band kaise karu", "volume kam nahi ho raha", "restart pc problem", "close tab meaning",
])
def test_questions_not_actions(question):
    assert not pc.parse_pc_commands(question)
    assert not planner.looks_like_possible_pc_intent(question)


@pytest.mark.parametrize("text", ["Hello Rahul!", "hello bhai", "Please Open kar do", "A  B, C aur D", "क्या हाल है?"])
def test_literal(text):
    action, = pc.parse_pc_commands("Type "+text)
    assert (action.kind, action.target, action.needs_confirm)==("type_text", text, True)


@pytest.mark.parametrize("text, target", [
    ("Chrome minimize karo","minimize|chrome"), ("maximize Chrome","maximize|chrome"),
    ("Chrome ko maximize kar do","maximize|chrome"), ("Chrome ko saamne lao","chrome"),
    ("sirf ye window band karo","close"), ("current tab band karo","close_tab"),
    ("last word delete karo","delete_word"), ("select all","select_all"),
    ("undo karo","undo"), ("new line","newline"), ("clipboard me kya hai","read"),
])
def test_commands(text,target):
    assert pc.parse_pc_commands(text)[0].target==target


def test_windows():
    windows = [(1,"Chrome tips","notepad.exe",False), (2,"A","chrome.exe",False), (3,"B","chrome.exe",True)]
    assert targets.matching_windows(pc.parse_pc_command("Chrome band karo"),windows)==windows[1:]
    assert targets.matching_windows(pc.parse_pc_command("close window"),windows)==windows[:1]
    assert not targets.matching_windows(pc.parse_pc_command("close window"),windows[2:])


def test_private_default(monkeypatch):
    assert not AppSettings().pc_suggestions
    monkeypatch.setattr(pc,"lookup_learned_command",lambda *args: pytest.fail("automatic replay"))
    assert not pc.parse_pc_commands("random phrase")
    assert not pc.parse_pc_commands("one, two, three, four")


def test_file_scope(tmp_path,monkeypatch):
    monkeypatch.setattr(targets.Path,"home",lambda:tmp_path)
    for name in ("Desktop","Downloads"):
        folder = tmp_path/name
        folder.mkdir()
        for f in ("resume.pdf","resume2.txt","resume.exe","resume.lnk"):
            (folder/f).touch()
    action, = pc.parse_pc_commands("Downloads mein resume kholo")
    found = targets.find_files(action.target,action.folder)
    assert found==[tmp_path/"Downloads"/p for p in ("resume.pdf","resume2.txt")]
    assert not targets.open_selected(tmp_path/"Downloads/resume.exe")[0]


@pytest.fixture
def desktop(monkeypatch):
    monkeypatch.setenv("QT_QPA_PLATFORM","offscreen")
    pytest.importorskip("PySide6.QtWidgets")
    from src import main
    app = main.QApplication.instance() or main.QApplication([])
    pet = main.DesktopPetApp.__new__(main.DesktopPetApp)
    if isinstance(pet, main.QObject):
        main.QObject.__init__(pet)
    pet._settings = AppSettings()
    pet._settings_open = pet._locked = False
    pet._pet = Mock()
    pet._pc_confirm = Mock(return_value=False)
    pet._pc_choose = Mock(return_value=0)
    yield pet
    app.processEvents()


@pytest.mark.parametrize("cmd",["wifi off","bluetooth off","clipboard clear karo","read clipboard","shutdown","restart pc","lock pc","screenshot lo"])
def test_cancel(desktop,cmd,monkeypatch):
    execute=Mock()
    monkeypatch.setattr(pc,"execute_pc_action",execute)
    assert "cancel" in desktop._run_pc_actions(pc.parse_pc_commands(cmd)).lower()
    desktop._pc_confirm.assert_called_once()
    execute.assert_not_called()


@pytest.mark.parametrize("cmd",["move mouse to 1 2","click Save","double click","scroll down 3",
                                 "rename Downloads/a.txt to b.txt","move Downloads/a.txt to Desktop"])
def test_disabled(desktop,cmd,monkeypatch):
    execute=Mock()
    monkeypatch.setattr(pc,"execute_pc_action",execute)
    assert "disabled" in desktop._run_pc_actions(pc.parse_pc_commands(cmd))
    execute.assert_not_called()


def test_selection(desktop,monkeypatch):
    windows = [(1,"A","chrome.exe",False), (2,"B","chrome.exe",False)]
    monkeypatch.setattr(pc,"_list_user_windows",lambda:windows)
    called=[]
    monkeypatch.setattr(targets,"operate",lambda w,a:(True, str(called.append(w[0]))))
    desktop._pc_confirm.return_value=True
    desktop._pc_choose.return_value=1
    desktop._run_pc_actions(pc.parse_pc_commands("Chrome band karo"))
    assert called==[2]
    desktop._run_pc_actions(pc.parse_pc_commands("Chrome ki saari windows band karo"))
    assert called==[2,1,2]


def test_file_cancel_and_pick(desktop,monkeypatch):
    paths=[targets.Path("A.pdf"),targets.Path("B.pdf")]
    monkeypatch.setattr(targets,"find_files",lambda *_:paths)
    send=Mock(return_value=(True,"Open request sent"))
    monkeypatch.setattr(targets,"open_selected",send)
    desktop._pc_confirm.return_value=True
    desktop._pc_choose.return_value=None
    desktop._run_pc_actions(pc.parse_pc_commands("find file abc"))
    send.assert_not_called()
    desktop._pc_choose.return_value=1
    desktop._run_pc_actions(pc.parse_pc_commands("find file def"))
    send.assert_called_once_with(paths[1])


def test_background_and_repeat(desktop,monkeypatch):
    threads=[]
    def fake(action):
        threads.append(threading.get_ident())
        return True,"App detected"
    monkeypatch.setattr(pc,"execute_pc_action",fake)
    actions=pc.parse_pc_commands("Chrome kholo")
    assert "detected" in desktop._run_pc_actions(actions)
    assert "Duplicate" in desktop._run_pc_actions(actions)
    assert len(threads)==1 and threads[0]!=threading.get_ident()


def test_input_guard(monkeypatch):
    pytest.importorskip("PySide6")
    from src import dictation_ui as editor
    gui=SimpleNamespace(GetWindowLong=lambda *_:0,GetClassName=lambda _: "Edit",
                        IsWindowEnabled=lambda _:True,GetForegroundWindow=lambda:1)
    monkeypatch.setitem(sys.modules,"win32gui",gui)
    monkeypatch.setattr(targets,"activate",lambda _:True)
    monkeypatch.setattr(targets,"still_same",lambda _:True)
    monkeypatch.setattr(editor,"modifiers",lambda:False)
    monkeypatch.setattr(editor,"focus",Mock(side_effect=[(1,2),(1,3)]))
    sent=Mock(return_value=True)
    monkeypatch.setattr(editor,"insert",sent)
    args=((1,"Document","notepad.exe",False),pc.parse_pc_command("type Hello!"),"")
    assert not targets.key_action(*args)[0]
    sent.assert_not_called()
    monkeypatch.setattr(editor,"focus",lambda:(1,2))
    gui.GetWindowLong=lambda *_:0x20
    assert not targets.key_action(*args)[0]
    sent.assert_not_called()
    gui.GetWindowLong=lambda *_:0
    assert targets.key_action(*args)[0]
    sent.assert_called_once_with("Hello!",(1,2))


def test_window_change_aborts(monkeypatch):
    gui=SimpleNamespace(PostMessage=Mock())
    monkeypatch.setitem(sys.modules,"win32gui",gui)
    monkeypatch.setattr(pc,"_list_user_windows",lambda:[(5,"B","notepad.exe",False)])
    assert not targets.operate((5,"A","notepad.exe",False),pc.parse_pc_command("close window"))[0]
    gui.PostMessage.assert_not_called()


def test_no_partial_disabled_routine(desktop,monkeypatch):
    execute=Mock()
    monkeypatch.setattr(pc,"execute_pc_action",execute)
    msg=desktop._run_pc_actions(pc.parse_pc_commands("Chrome kholo aur click Save"))
    assert "disabled" in msg
    execute.assert_not_called()


def test_no_titles(monkeypatch):
    monkeypatch.setattr(pc,"_list_user_windows",lambda:pytest.fail("No window scanning for planner"))
    assert pc.get_live_pc_context()==""


def test_three_action_cap(desktop,monkeypatch):
    execute=Mock()
    monkeypatch.setattr(pc,"execute_pc_action",execute)
    assert "3" in desktop._run_pc_actions(pc.parse_pc_commands("mute aur new tab aur chrome kholo aur volume 25%"))
    execute.assert_not_called()


def test_failed_action_stops_sequence(desktop,monkeypatch):
    execute=Mock(return_value=(False,"Launch not verified"))
    monkeypatch.setattr(pc,"execute_pc_action",execute)
    msg=desktop._run_pc_actions(pc.parse_pc_commands("Chrome kholo aur volume kam karo"))
    assert "Skipped" in msg and "not verified" in msg
    execute.assert_called_once()
