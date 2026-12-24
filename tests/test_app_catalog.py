import sys
from types import SimpleNamespace
import pytest
from src import app_catalog as catalog, pc_control as pc, pc_targets as targets


@pytest.fixture
def installed(monkeypatch):
    apps = {"demo studio": ("Demo Studio", "demo.lnk"),
            "studio lite": ("Studio Lite", "lite.lnk")}
    monkeypatch.setattr(pc, "_INSTALLED_APPS_CACHE", apps)
    monkeypatch.setattr(pc, "_APP_PATHS", {"demo.lnk": "bin/editor.exe"})
    return apps


def test_discovered_open(installed):
    action, = pc.parse_pc_commands("Demo Studio ko open kar do")
    assert action.target == "demo.lnk" and action.needs_confirm
    assert pc.parse_pc_command("studio kholo").kind == "choose_app"
    assert not pc.parse_pc_commands("Demo Studio mat kholo")
    assert not pc.parse_pc_commands("Demo Studio band mat karo")
    assert pc.parse_pc_command("demo studo kholo").needs_confirm


@pytest.mark.parametrize("text, kind", [
    ("mere PC mein kaun kaun se apps hain?", "list_apps"),
    ("installed apps dikhao", "list_apps"),
    ("Demo Studio installed hai kya?", "check_app"),
    ("kaun kaun se apps khule hain?", "list_windows"),
    ("sab minimize kar do", "hotkey"),
])
def test_queries(text, kind):
    action, = pc.parse_pc_commands(text)
    assert action.kind == kind


@pytest.mark.parametrize("command, target", [
    ("Demo Studio ko chhota kar do", "minimize|demo studio"),
    ("maximize Demo Studio", "maximize|demo studio"),
    ("Demo Studio bada karo", "maximize|demo studio"),
    ("Demo Studio ko band karo", "demo studio"),
    ("Demo Studio par jao", "demo studio"),
])
def test_process_resolution(installed, monkeypatch, command, target):
    action, = pc.parse_pc_commands(command)
    assert action.target == target
    assert action.needs_confirm == (action.kind=="close_app")
    windows = [(1,"Demo Studio","chrome.exe",False),(2,"Project","editor.exe",True)]
    monkeypatch.setattr(catalog,"window_names",lambda h: ("bin/editor.exe" if h==2 else "", set()))
    assert targets.matching_windows(action,windows)==windows[1:]


def test_store(installed, monkeypatch):
    installed["my notes"] = ("My Notes", r"shell:AppsFolder\Example_123!App")
    monkeypatch.setattr(catalog,"window_names",lambda h: ("",set()))
    monkeypatch.setattr(catalog,"store_id",lambda h: installed["my notes"][1])
    win = [(1,"Untitled","abc.exe",False)]
    assert targets.matching_windows(pc.parse_pc_command("my notes minimize karo"),win)==win


def test_window_operations(monkeypatch):
    win = (3,"Project","editor.exe",False)
    state = []
    gui = SimpleNamespace(ShowWindow=lambda h,v:state.append(v), IsIconic=lambda h:state[-1]==6,
                          GetWindowPlacement=lambda h:(0,state[-1]), IsWindow=lambda h:False,
                          PostMessage=lambda h,v,*args:state.append(v))
    monkeypatch.setitem(sys.modules, "win32gui",gui)
    monkeypatch.setattr(pc,"_list_user_windows",lambda:[win])
    for text in ("Demo Studio minimize karo","Demo Studio maximize karo","Demo Studio band karo"):
        assert targets.operate(win,pc.parse_pc_command(text))[0]
    assert state==[6,3,0x10]


def test_discover(monkeypatch, tmp_path):
    exe = tmp_path / "editor.exe"
    exe.touch()
    (tmp_path / "Demo Studio.lnk").touch()
    (tmp_path / "Uninstall.lnk").touch()
    shell = SimpleNamespace(CreateShortcut=lambda link:SimpleNamespace(TargetPath=str(exe)))
    items = [SimpleNamespace(Name="My Notes", Path="Example_123!App")]
    namespace = SimpleNamespace(NameSpace=lambda _: SimpleNamespace(Items=lambda:items))
    dispatch = lambda name: shell if name=="WScript.Shell" else namespace
    constants = SimpleNamespace(CSIDL_PROGRAMS=1,CSIDL_COMMON_PROGRAMS=2,
                                CSIDL_DESKTOPDIRECTORY=3,CSIDL_COMMON_DESKTOPDIRECTORY=4)
    folders = SimpleNamespace(SHGetFolderPath=lambda *args:str(tmp_path))
    monkeypatch.setitem(sys.modules,"pythoncom",SimpleNamespace(CoInitialize=lambda:None,CoUninitialize=lambda:None))
    monkeypatch.setitem(sys.modules,"win32com.client",SimpleNamespace(Dispatch=dispatch))
    monkeypatch.setitem(sys.modules,"win32com.shell",SimpleNamespace(shell=folders,shellcon=constants))
    monkeypatch.setattr(catalog,"registered",lambda:[str(exe)])
    apps,paths = catalog.discover()
    assert set(apps)=={"my notes","demo studio","editor"}
    assert paths[apps["demo studio"][1]]==catalog.os.path.normcase(str(exe))
    monkeypatch.setattr(pc,"_INSTALLED_APPS_CACHE",apps)
    assert pc.parse_pc_command("My Notes kholo").target==r"shell:AppsFolder\Example_123!App"
