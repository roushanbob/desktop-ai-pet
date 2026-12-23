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


@pytest.fixture
def ui(monkeypatch, tmp_path):
    monkeypatch.setenv("QT_QPA_PLATFORM","offscreen")
    pytest.importorskip("PySide6.QtWidgets")
    from src import main
    app = main.QApplication.instance() or main.QApplication([])
    monkeypatch.setattr(main, "load_settings", lambda: AppSettings(api_key="test"))
    monkeypatch.setattr(main, "save_settings", lambda s: save_settings(s, tmp_path))
    pet = main.DesktopPetApp(app)
    yield main, pet
    app.processEvents()


def test_balanced_click_wake_and_plain_chat(ui, monkeypatch):
    main, pet = ui
    review = Mock()
    monkeypatch.setattr(main, "request_image", review)
    pet._live.start_session = Mock()
    pet.toggle_voice_session()
    pet._on_wake_word_detected("test", 1)
    assert pet._live.start_session.call_count == 2
    pet._live.start_session.assert_called_with()
    pet._text_client.stream_reply = Mock()
    pet._on_chat_send("Hi", False)
    assert pet._text_client.stream_reply.call_args.kwargs["capture"] is None
    review.assert_not_called()


def test_cancel_and_privacy_mode(ui, monkeypatch):
    main, pet = ui
    pet._settings.review_before_sharing = True
    review = Mock(return_value=None)
    monkeypatch.setattr(main, "request_image", review)
    pet._live.send_screen_bundle = Mock()
    pet._text_client.stream_reply = Mock()
    for mode in ("Balanced","Privacy Mode"):
        pet._settings.screen_mode = mode
        pet._on_chat_send("Explain", True)
        pet._on_highlight_captured([(1,2),(80,80)])
    assert review.call_count == 2
    pet._live.send_screen_bundle.assert_not_called()
    pet._text_client.stream_reply.assert_not_called()


def test_lock_cancels_and_persists(ui, monkeypatch, tmp_path):
    main, pet = ui
    pet._settings.review_before_sharing = True
    pet._live._resumption_handle = "old"
    pet._live.start_session = Mock()
    pet._fallback_voice.start_turn = Mock()
    def panic(*args):
        pet._emergency()
        return p.approved(Image.new("RGB",(20,20)), "area")
    monkeypatch.setattr(main, "request_image", panic)
    pet._text_client.stream_reply = Mock()
    pet._on_chat_send("Explain",True)
    assert load_settings(tmp_path).privacy_locked
    assert pet._live._stop_event.is_set() and pet._fallback_voice._stop_event.is_set()
    assert pet._wake._stop_event.is_set() and pet._text_client._image_stop.is_set()
    assert pet._live._resumption_handle is None
    pet._on_live_quota_exhausted(None,"")
    pet.toggle_voice_session()
    pet._live.start_session.assert_not_called()
    pet._fallback_voice.start_turn.assert_not_called()
    pet._text_client.stream_reply.assert_not_called()


def test_review_masks_and_resets_consent(ui):
    from src.privacy_ui import Review
    r = Review(Image.new("RGB",(200,100),"white"),"area")
    assert not r.send.isEnabled()
    r.scan(False)
    r.confirm.setChecked(True)
    assert r.send.isEnabled()
    for op, rect in [("Crop",(10,10,150,90)), ("Blur",(5,5,80,70)), ("Redact",(10,10,70,70))]:
        r.canvas.rect_px = rect
        r.changed()
        r.apply(op)
        assert not r.send.isEnabled()
    bundle = p.approved(r.canvas.image, "area")
    assert not bundle.crop_jpeg and not bundle.window_title
    result = Image.open(io.BytesIO(bundle.full_jpeg))
    assert result.size == (140,80)
    assert max(result.getpixel((35,35))) < 5
    r.reject()


def test_only_approved_image_sent(ui, monkeypatch):
    pytest.importorskip("google.genai")
    from src import compat
    from src.screen_overlay import CaptureBundle
    _, pet = ui
    bundle = CaptureBundle(b"approved", b"private", (0,0), "area", 1, "private title")
    client = MagicMock()
    client.__enter__.return_value = client
    client.models.generate_content_stream.return_value = [NS(text="ok")]
    client.models.generate_content.return_value = NS(text="ok")
    monkeypatch.setattr(compat, "client_for", lambda *_: client)
    monkeypatch.setattr(compat, "candidates", lambda *_: ["A"])
    done = threading.Event()
    pet._text_client.stream_reply("check",bundle,Mock(),lambda _: done.set(),Mock())
    assert done.wait(3)
    pet._fallback_voice._ask_gemini_flash_audio(b"audio",bundle,"")
    for content in [client.models.generate_content_stream.call_args.kwargs["contents"][-1],
                    client.models.generate_content.call_args.kwargs["contents"]]:
        images = [part.inline_data.data for part in content.parts if part.inline_data and part.inline_data.mime_type=="image/jpeg"]
        assert images == [b"approved"]
        assert "private title" not in str(content)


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


def test_global_hotkey(ui, monkeypatch):
    import sys
    _, pet = ui
    keys = NS(ctrl=1, ctrl_l=1, ctrl_r=2, shift=3, shift_l=3, shift_r=4)
    listener = Mock()
    keyboard = NS(Listener=listener, Key=keys)
    monkeypatch.setitem(sys.modules,"pynput",NS(keyboard=keyboard, mouse=Mock()))
    pet._shift_hook.start()
    press = listener.call_args.kwargs["on_press"]
    key = Mock(vk=80)
    press(1)
    press(key)
    assert not pet._locked
    press(3)
    press(key)
    assert pet._locked


def test_live_upload_only_one_frame(ui, monkeypatch):
    import asyncio
    import sys
    from unittest.mock import AsyncMock
    pytest.importorskip("google.genai")
    from src import compat
    from src.screen_overlay import CaptureBundle
    _, pet = ui
    live = pet._live
    client = MagicMock()
    session = MagicMock()
    session.send_realtime_input = AsyncMock()
    client.aio.__aenter__.return_value = client.aio
    client.aio.__aenter__.return_value.live.connect.return_value.__aenter__.return_value = session
    monkeypatch.setattr(compat, "client_for", lambda *_:client)
    monkeypatch.setitem(sys.modules, "sounddevice", MagicMock())
    bundle = CaptureBundle(b"approved", b"never send", (0,0), "area", 1, "sensitive")
    live._latest = (bundle,"")
    live._pending_initial_bundle = bundle
    live._had_image = True
    async def receive():
        await asyncio.sleep(0.02)
        live._stop_event.set()
        yield NS()
    session.receive = receive
    asyncio.run(asyncio.wait_for(live._live_session_main("test"), 3))
    calls = session.send_realtime_input.await_args_list
    assert [c.kwargs["video"].data for c in calls if "video" in c.kwargs] == [b"approved"]
    assert "sensitive" not in str(calls)
    assert live._latest == (None, "")
