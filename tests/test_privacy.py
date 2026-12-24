import io
import threading
from types import SimpleNamespace as NS
from unittest.mock import Mock, MagicMock
import pytest
from PIL import Image
from src import privacy as p
from src.config import AppSettings, load_settings, save_settings


def test_upgrade_cannot_auto_attach(tmp_path):
    (tmp_path / "settings.json").write_text('{"include_screen_default": true}')
    settings = load_settings(tmp_path)
    assert settings.screen_mode == "Balanced" and not settings.include_screen_default
    assert settings.auto_redact
    assert p.scope(settings.screen_mode) == "window"
    assert p.scope(settings.screen_mode, True) == "area"


@pytest.mark.parametrize("mode,expected", [
    ("Ask Every Time", "ask"), ("Selected Area Only", "area"),
    ("Full Screen", "screen"), ("Active Window Only", "window"),
])
def test_scopes(mode, expected):
    assert p.scope(mode) == expected
    with pytest.raises(p.Denied):
        p.scope("Privacy Mode", True)
    with pytest.raises(p.Denied):
        p.scope("invalid")


def test_no_capture_outside_selection():
    assert p.bounds([(-200, 150), (-400, 70)]) == (-400, 70, -200, 150)
    with pytest.raises(p.Denied):
        p.bounds([(15, 20), (300, 22)])


@pytest.mark.parametrize("app,title", [("WhatsApp.exe",""), ("Telegram.exe",""), ("chrome.exe","Incognito"),
                                        ("firefox.exe","Private Browsing"), ("","unknown"), ("web","Netbanking"),
                                        ("notepad.exe","MINE"), ("KeePassXC.exe","Personal")])
def test_intersecting_blocked_windows(app, title):
    w = p.Window(1, app, title, (10,10,100,100))
    with pytest.raises(p.Denied):
        p.check_windows([w], (95,95,200,200), p.DEFAULT_BLOCK+"\nmine")
    p.check_windows([w], (101,101,201,201), p.DEFAULT_BLOCK+"\nmine")


def test_focus_change_or_occlusion():
    w = p.Window(1, "editor", "test", (0,0,100,100))
    other = p.Window(2, "other", "new", (60,60,110,110))
    for wins in ([other], [other,w]):
        with pytest.raises(p.Denied):
            p.check_windows(wins, w.rect, "", w)
    p.check_windows([w,other], w.rect, "", w)


@pytest.mark.parametrize("sample", ["OTP 7956", "abcd@example.org", "Password", "Bearer x", "1234 5678 9012",
                                    "ABCDE1234F", "98765 43210", "4111-1111-1111-1111", "API key"])
def test_sensitive_lines(sample):
    image = Image.new("RGB", (200,100), "white")
    assert p.mask_lines(image, [([(5,15),(95,25)], sample, .91)]) == 1
    assert image.getpixel((150,20)) == (0,0,0)
    assert image.getpixel((150,65)) == (255,255,255)


def test_real_offline_ocr():
    import importlib.util
    if not (importlib.util.find_spec("rapidocr") or importlib.util.find_spec("rapidocr_onnxruntime")):
        pytest.skip("rapidocr not installed")
    from PIL import ImageDraw, ImageFont
    image = Image.new("RGB",(900,300),"white")
    try:
        font = ImageFont.truetype("DejaVuSans.ttf",36)
    except OSError:
        font = ImageFont.truetype("arial.ttf",36)
    draw = ImageDraw.Draw(image)
    draw.text((45,45),"Email: demo@example.org",font=font,fill="black")
    draw.text((45,150),"Public title",font=font,fill="black")
    assert p.local_scan(image) >= 1
    assert image.getpixel((30,66)) == (0,0,0)
    assert image.getpixel((30,166)) == (255,255,255)














def fake_windows(monkeypatch, windows, focus=(7,7)):
    import sys
    screen = MagicMock()
    screen.monitors = [{}, dict(left=0,top=0,width=1920,height=1080)]
    screen.grab.side_effect = lambda rect: NS(size=(rect[2]-rect[0],rect[3]-rect[1]),
        rgb=bytes((rect[2]-rect[0])*(rect[3]-rect[1])*3))
    wrapper = MagicMock()
    wrapper.__enter__.return_value = screen
    monkeypatch.setattr(p, "sys", NS(platform="win32"))
    monkeypatch.setattr(p, "windows", Mock(side_effect=windows))
    monkeypatch.setitem(sys.modules, "mss", NS(mss=lambda:wrapper))
    monkeypatch.setitem(sys.modules, "win32gui", NS(GetForegroundWindow=Mock(side_effect=focus)))
    return screen


def test_shift_drag_grabs_only_inside_rectangle(monkeypatch):
    screen = fake_windows(monkeypatch, [[], []])
    image = p.capture("area", [(150,200),(30,50)], p.DEFAULT_BLOCK)
    assert image.size == (120,150)
    screen.grab.assert_called_once_with((30,50,150,200))


def test_window_selection_focus_race(monkeypatch):
    window = p.Window(7, "notepad.exe","notes",(100,150,300,400))
    screen = fake_windows(monkeypatch, [[window],[window]], (7,9))
    with pytest.raises(p.Denied):
        p.capture("window", None, p.DEFAULT_BLOCK)
    screen.grab.assert_called_once_with(window.rect)


def test_block_before_grab(monkeypatch):
    blocked = p.Window(7, "whatsapp.exe","messages",(100,150,300,400))
    screen = fake_windows(monkeypatch, [[blocked]])
    with pytest.raises(p.Denied):
        p.capture("window", None, p.DEFAULT_BLOCK)
    screen.grab.assert_not_called()


def test_block_after_grab(monkeypatch):
    blocked = p.Window(8, "whatsapp.exe","messages",(100,150,300,400))
    fake_windows(monkeypatch, [[],[blocked]])
    with pytest.raises(p.Denied):
        p.capture("area", [(100,150),(300,400)], p.DEFAULT_BLOCK)




