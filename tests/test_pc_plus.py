import pytest
from src import pc_control as pc, pc_plus as plus, pc_ai_planner as ai

@pytest.mark.parametrize("phrase",["mute mat karo","wifi off mat karo","screenshot mat lena",
    "volume kam kaise karu","don't restart","how do I mute","स्क्रीनशॉट मत लेना","volume badhao aur mute nahi karna"])
def test_no_action(phrase,monkeypatch):
    monkeypatch.setattr(pc,"lookup_learned_command",lambda *_:pytest.fail("must block before cache"))
    assert not pc.parse_pc_commands(phrase)
    assert not ai.looks_like_possible_pc_intent(phrase)

def test_routine():
    text="Bhai coding ka mood hai, VS Code kholo, Chrome mein GitHub kholo, brightness 60% aur volume 30% kar do"
    actions=pc.parse_pc_commands("coding mode","coding mode = "+text)
    assert len(actions)==1 and actions[0].kind=="limit"
    actions=pc.parse_pc_commands("coding mode","coding mode = "+text.split(" aur volume")[0])
    assert [a.target for a in actions]==["code","https://github.com","60"]
    assert not pc.parse_pc_commands("volume 101%")
    assert pc.parse_pc_commands("unmute")[0].target=="unmute"

@pytest.mark.parametrize("phrase,kind,target",[
    ("click Save","button","save"),("buttons dikhao","buttons",""),
    ("mouse click","mouse","click"),("scroll down 5","mouse","scroll -5"),
    ("move mouse to 250,300","mouse","move 250 300")])
def test_desktop(phrase,kind,target):
    a,=pc.parse_pc_commands(phrase)
    assert (a.kind,a.target)==(kind,target)
    if kind=="button" or target=="click":
        assert a.needs_confirm

def test_files(tmp_path):
    for name in ("Downloads","Documents"):
        (tmp_path/name).mkdir()
    (tmp_path/"Downloads/a.txt").write_text("example")
    for cmd in ("create folder Notes in Documents","copy Downloads/a.txt to Documents/Notes",
                "rename Downloads/a.txt to b.txt","move Downloads/b.txt to Documents"):
        a,=pc.parse_pc_commands(cmd)
        assert a.needs_confirm and plus.manage(a.target,tmp_path)[0]
    assert (tmp_path/"Documents/Notes/a.txt").read_text()=="example"
    assert (tmp_path/"Documents/b.txt").read_text()=="example"
    with pytest.raises(ValueError):
        plus.manage("copy|Documents/b.txt|Documents",tmp_path)
    with pytest.raises(ValueError):
        plus.manage("rename|Documents/b.txt|../escape.txt",tmp_path)

def test_retry_stop():
    calls=[]
    def fail(a):
        calls.append(a.kind)
        return False,"failure"
    actions=pc.parse_pc_commands("volume 15% aur chrome kholo")
    assert "Skipped" in plus.sequence(actions,lambda a:plus.attempt(a,fail))
    assert calls==["volume","volume"]
    plus.attempt(pc.parse_pc_command("click"),fail)
    assert calls.count("mouse")==1

def test_audio(monkeypatch):
    from types import SimpleNamespace
    audio=pytest.importorskip("pycaw.pycaw")
    class Device:
        def SetMasterVolumeLevelScalar(self,value,_):
            self.value=value
        def GetMasterVolumeLevelScalar(self):
            return self.value
        def SetMute(self,value,_):
            self.muted=value
        def GetMute(self):
            return self.muted
    end=Device()
    monkeypatch.setattr(audio.AudioUtilities,"GetSpeakers",lambda:SimpleNamespace(EndpointVolume=end))
    assert plus.audio("mute")[0] and plus.audio("mute")[0] and end.muted
    assert plus.audio("unmute")[0] and not end.muted
    assert plus.audio("37")[0] and end.value==.37
    end.GetMasterVolumeLevelScalar=lambda:0
    assert not plus.audio("37")[0]
