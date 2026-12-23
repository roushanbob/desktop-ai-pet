"""Unit and asset integrity tests for AI Desktop Companion Pet."""

from __future__ import annotations

import ast
import io
import struct
import wave
from pathlib import Path

from PIL import Image

from src.config import AppSettings, load_settings, save_settings
from src.gemini_live import build_live_model_candidates, is_quota_or_capacity_error
from src.ghost_mode import classify_activity_mood, is_rect_fullscreen
from src.screen_overlay import (
    SMART_CROP_SIZE,
    annotate_cursor_and_crop,
    annotate_underline_and_crop,
)
from src.voice_fallback import (
    compute_pcm16_rms,
    enhance_pcm16_chunk,
    normalize_pcm16,
    pcm16_to_wav_bytes,
    strip_markdown_for_speech,
)

REPO_ROOT = Path(__file__).resolve().parent.parent
SRC_DIR = REPO_ROOT / "src"
ASSETS_DIR = REPO_ROOT / "assets"


def test_all_python_files_parse_cleanly():
    py_files = list(SRC_DIR.glob("*.py"))
    assert len(py_files) >= 9
    for f in py_files:
        source = f.read_text(encoding="utf-8")
        ast.parse(source, filename=str(f))


def test_settings_roundtrip_and_system_prompt(tmp_path: Path):
    s = AppSettings(
        api_key="test-key-123",
        pet_name="Pixel",
        live_model="gemini-live-1",
        text_model="gemini-3.8-flash",
        voice_name="Kore",
        language="Hinglish (Hindi + English)",
        pet_size=160,
        wake_word_enabled=True,
        auto_ghost_enabled=True,
        live_idle_timeout_seconds=45,
        prefer_fallback_voice=True,
    )
    saved = save_settings(s, custom_dir=tmp_path)
    assert saved.exists()

    loaded = load_settings(custom_dir=tmp_path)
    assert loaded.api_key == "test-key-123"
    assert loaded.pet_name == "Pixel"
    assert loaded.pet_size == 160
    assert loaded.wake_word_enabled is True
    assert loaded.live_idle_timeout_seconds == 45
    assert loaded.prefer_fallback_voice is True
    assert "Pixel" in loaded.build_system_instruction()
    assert "latest approved image" in loaded.build_system_instruction()


def test_ghost_mode_fullscreen_and_activity_moods():
    mon = (0, 0, 1920, 1080)
    assert is_rect_fullscreen((0, 0, 1920, 1080), mon) is True
    assert is_rect_fullscreen((-1, 0, 1921, 1080), mon) is True
    assert is_rect_fullscreen((100, 100, 1400, 900), mon) is False

    assert classify_activity_mood("main.py - desktop-ai-pet - Visual Studio Code") == "coding"
    assert classify_activity_mood("Windows PowerShell") == "coding"
    assert classify_activity_mood("Fatal Error - Application Crash") == "surprised"
    assert classify_activity_mood("YouTube - Music Video") == "normal"


def test_cursor_red_ring_and_smart_2x_crop():
    sample = Image.new("RGB", (1920, 1080), (30, 41, 59))
    full_jpeg, crop_jpeg = annotate_cursor_and_crop(
        sample, 960, 540, capture_id=3, window_title="WhatsApp"
    )

    full_img = Image.open(io.BytesIO(full_jpeg))
    crop_img = Image.open(io.BytesIO(crop_jpeg))

    assert full_img.width == 1280
    assert full_img.height == 720
    assert crop_img.size == (SMART_CROP_SIZE, SMART_CROP_SIZE)


def test_neon_underline_and_smart_2x_crop():
    sample = Image.new("RGB", (1920, 1080), (20, 20, 35))
    pts = [(400, 500), (460, 505), (520, 502), (580, 508)]
    full_jpeg, crop_jpeg = annotate_underline_and_crop(
        sample, pts, capture_id=4, window_title="Chrome - YouTube"
    )

    full_img = Image.open(io.BytesIO(full_jpeg))
    crop_img = Image.open(io.BytesIO(crop_jpeg))

    assert full_img.width == 1280
    assert crop_img.size == (SMART_CROP_SIZE, SMART_CROP_SIZE)


def test_quota_detection_and_live_fallback_chain():
    assert is_quota_or_capacity_error("429 RESOURCE_EXHAUSTED: quota exceeded") is True
    assert is_quota_or_capacity_error("1011 Service is currently unavailable") is True
    assert is_quota_or_capacity_error("Invalid API key") is False

    exhausted = {"gemini-live-1": 1000.0}
    cands = build_live_model_candidates("gemini-live-1", exhausted, now=1100.0)
    assert "gemini-live-1" not in cands
    assert cands[0] == "gemini-3.8-live"
    assert "gemini-4-live" in cands


def test_fallback_voice_pcm_wav_and_markdown_clean():
    silence = b"\x00\x00" * 160
    assert compute_pcm16_rms(silence) == 0.0

    loud = struct.pack("<" + "h" * 160, *([2000] * 160))
    assert compute_pcm16_rms(loud) == 2000.0

    wav_bytes = pcm16_to_wav_bytes(loud, 16000)
    with wave.open(io.BytesIO(wav_bytes), "rb") as wf:
        assert wf.getnchannels() == 1
        assert wf.getframerate() == 16000
        assert wf.getnframes() == 160

    cleaned = strip_markdown_for_speech("Click **Send** and run `python main.py`!")
    assert "*" not in cleaned
    assert "`" not in cleaned
    assert "Send" in cleaned


def test_all_assets_exist_and_are_valid():
    expected_webps = [
        "pet_idle.webp",
        "pet_listening.webp",
        "pet_thinking.webp",
        "pet_speaking.webp",
        "pet_dragging.webp",
        "pet_sleep.webp",
        "pet_coding.webp",
        "pet_surprised.webp",
    ]
    for name in expected_webps:
        path = ASSETS_DIR / name
        assert path.exists(), f"Missing sprite: {name}"
        img = Image.open(path)
        assert getattr(img, "is_animated", False) is True
        assert getattr(img, "n_frames", 1) >= 6

    ico = ASSETS_DIR / "icon.ico"
    assert ico.exists()
    assert Image.open(ico).format == "ICO"
    assert (ASSETS_DIR / "pet_avatar.png").exists()

    for wav_name in ("cue_wake.wav", "cue_listen_stop.wav", "cue_highlight.wav"):
        wav_path = ASSETS_DIR / wav_name
        assert wav_path.exists()
        with wave.open(str(wav_path), "rb") as wf:
            assert wf.getnchannels() == 1
            assert wf.getnframes() > 0


def test_echo_gate_mutes_mic_during_speaker_playback():
    from src.gemini_live import GeminiLiveManager

    live = GeminiLiveManager(AppSettings(api_key="test"))
    assert live.is_mic_muted_for_echo(now=100.0) is False

    # Queued speaker audio must mute mic
    live._playback_queue.put_nowait(b"\x00\x01" * 100)
    assert live.is_mic_muted_for_echo(now=100.0) is True
    live._drain_playback()
    assert live.is_mic_muted_for_echo(now=100.0) is False

    # Echo-tail guard window must keep mic muted until expiry
    live._speaker_active_until = 100.55
    assert live.is_mic_muted_for_echo(now=100.20) is True
    assert live.is_mic_muted_for_echo(now=100.60) is False


def test_enhance_and_normalize_quiet_pcm16():
    # Quiet speech (~300 amplitude) should be boosted cleanly without clipping
    quiet_speech = struct.pack("<" + "h" * 400, *([300, -300] * 200))
    enhanced = enhance_pcm16_chunk(quiet_speech)
    assert compute_pcm16_rms(enhanced) > compute_pcm16_rms(quiet_speech) * 2.0

    # Near-silence (~20 amplitude) should NOT be amplified
    quiet_noise = struct.pack("<" + "h" * 400, *([20, -20] * 200))
    assert enhance_pcm16_chunk(quiet_noise) == quiet_noise

    # Full-utterance normalization boosts quiet recordings safely
    norm = normalize_pcm16(quiet_speech)
    assert compute_pcm16_rms(norm) > compute_pcm16_rms(quiet_speech) * 3.0


def test_capture_direct_screen_cursor_and_underline(monkeypatch):
    import sys
    from types import SimpleNamespace as NS
    from src import screen_overlay as so

    class _FakeMSS:
        monitors = [{}, {"left": 0, "top": 0, "width": 1920, "height": 1080}]

        def __enter__(self):
            return self

        def __exit__(self, *args):
            return False

        def grab(self, mon):
            return NS(size=(mon["width"], mon["height"]), rgb=bytes(mon["width"] * mon["height"] * 3))

    monkeypatch.setitem(sys.modules, "mss", NS(mss=lambda: _FakeMSS()))
    monkeypatch.setattr(so, "get_physical_cursor_pos", lambda: (500, 400))
    monkeypatch.setattr(so, "_active_window_title", lambda: "Visual Studio Code")

    b_cur = so.capture_direct_screen()
    assert b_cur.mode == "cursor"
    assert Image.open(io.BytesIO(b_cur.full_jpeg)).width == 1280
    assert Image.open(io.BytesIO(b_cur.crop_jpeg)).size == (SMART_CROP_SIZE, SMART_CROP_SIZE)

    b_und = so.capture_direct_screen([(200, 300), (500, 310), (700, 305)])
    assert b_und.mode == "underline"
    assert Image.open(io.BytesIO(b_und.full_jpeg)).width == 1280
    assert Image.open(io.BytesIO(b_und.crop_jpeg)).size == (SMART_CROP_SIZE, SMART_CROP_SIZE)


def test_custom_wake_phrase_matching():
    from src.wake_word import is_onnx_wake_model, matches_custom_wake_phrase

    assert is_onnx_wake_model("hey_jarvis") is True
    assert is_onnx_wake_model("bob") is False
    assert is_onnx_wake_model("hey chotu") is False

    assert matches_custom_wake_phrase("Hey Bob!", "bob") is True
    assert matches_custom_wake_phrase("hey bob suno", "hey bob") is True
    assert matches_custom_wake_phrase("hey chotu help karo", "hey chotu") is True
    assert matches_custom_wake_phrase("Chotu help karo", "hey chotu") is False  # strict: requires greeting
    assert matches_custom_wake_phrase("hello world", "hey bob") is False
    assert matches_custom_wake_phrase("00:00", "hey bob") is False
    assert matches_custom_wake_phrase("NONE", "hey bob") is False
    assert matches_custom_wake_phrase("Hi.", "hey bob") is False
    assert matches_custom_wake_phrase("behind it and finally giving me", "hey bob") is False
    assert matches_custom_wake_phrase("Rehab", "hey bob", threshold=0.55) is False
    assert matches_custom_wake_phrase("rebobo", "hey bob", threshold=0.55) is False
    assert matches_custom_wake_phrase("Bob is playing a video right now on youtube", "hey bob") is False
    assert matches_custom_wake_phrase("heybob", "hey bob", threshold=0.55) is True


def test_barge_in_and_offline_first_router(monkeypatch):
    from src import local_stt, pc_control
    from src.gemini_live import GeminiLiveManager
    from src.voice_fallback import FallbackVoiceManager

    # 1. Offline new PC commands: time/date, folder, quick math
    assert pc_control.parse_pc_command("time kya hua").kind == "time_date"
    assert pc_control.parse_pc_command("aaj ki date batao").kind == "time_date"
    assert pc_control.parse_pc_command("downloads kholo").kind == "open_folder"
    math_act = pc_control.parse_pc_command("25 plus 37")
    assert math_act is not None and math_act.kind == "quick_math"
    ok, msg = pc_control.execute_pc_action(math_act)
    assert ok and "= 62" in msg

    # 2. GeminiLiveManager.interrupt_speech() drains playback and exits speaking state
    live = GeminiLiveManager(AppSettings(api_key="test"))
    live._session_active = True
    live._playback_queue.put_nowait(b"\x01\x02" * 50)
    live._speaker_active_until = 9999999999.0
    assert live.is_speaking() is True
    assert live.interrupt_speech() is True
    assert live.is_speaking() is False

    # 3. FallbackVoiceManager offline-first router executes local command with 0 API calls
    fb = FallbackVoiceManager(AppSettings(api_key=""))
    monkeypatch.setattr(local_stt, "is_available", lambda: True)
    monkeypatch.setattr(local_stt, "transcribe_pcm16", lambda pcm, sr=16000, hint_prompt=None: "25 plus 37")
    res = fb._try_offline_pc_command(b"\x00\x01" * 4000)
    assert res is not None
    assert res[0] == "25 plus 37" and "62" in res[1]

    # 4. Unrecognized conversational speech returns None -> falls back to Gemini API
    monkeypatch.setattr(local_stt, "transcribe_pcm16", lambda pcm, sr=16000, hint_prompt=None: "quantum physics samjhao")
    assert fb._try_offline_pc_command(b"\x00\x01" * 4000) is None


def test_pc_control_devanagari_and_screen_short():
    from src import pc_control

    assert pc_control.parse_pc_command("screen short lelo").kind == "screenshot"
    assert pc_control.parse_pc_command("स्क्रीनशॉट ले लो").kind == "screenshot"
    assert pc_control.parse_pc_command("स्क्रीन शॉट लेना").kind == "screenshot"
    assert pc_control.parse_pc_command("क्रोम खोलो").kind == "open_app"
    assert pc_control.parse_pc_command("वॉल्यूम बढ़ाओ").kind == "volume"


def test_pc_control_wifi_bt_brightness_power_and_media_play():
    from src import pc_control

    assert pc_control.parse_pc_command("wifi off karo").kind == "wifi"
    assert pc_control.parse_pc_command("wifi on").target == "on"
    assert pc_control.parse_pc_command("bluetooth band karo").target == "off"
    assert pc_control.parse_pc_command("bluetooth on karo").target == "on"

    assert pc_control.parse_pc_command("brightness badhao").target == "up"
    assert pc_control.parse_pc_command("brightness kam karo").target == "down"
    assert pc_control.parse_pc_command("brightness 60% set karo").target == "60"

    sd = pc_control.parse_pc_command("pc shutdown karo")
    assert sd is not None and sd.kind == "power" and sd.target == "shutdown" and sd.needs_confirm is True
    rs = pc_control.parse_pc_command("restart pc")
    assert rs is not None and rs.kind == "power" and rs.target == "restart" and rs.needs_confirm is True
    sl = pc_control.parse_pc_command("laptop sleep mode")
    assert sl is not None and sl.kind == "power" and sl.target == "sleep" and sl.needs_confirm is True

    m1 = pc_control.parse_pc_command("dj song play kar do")
    assert m1 is not None and m1.kind == "play_music" and "dj" in m1.target
    m2 = pc_control.parse_pc_command("youtube pe lofi song chalao")
    assert m2 is not None and m2.kind == "play_youtube" and "lofi" in m2.target
    m3 = pc_control.parse_pc_command("comedy video play kar do")
    assert m3 is not None and m3.kind == "play_youtube" and "comedy" in m3.target


def test_custom_shortcuts_parser():
    from src.screen_overlay import parse_shortcut_combo

    assert parse_shortcut_combo("Ctrl+Shift+H") == (frozenset({"ctrl", "shift"}), "h")
    assert parse_shortcut_combo("Ctrl+Alt+Space") == (frozenset({"ctrl", "alt"}), "space")
    assert parse_shortcut_combo("Alt+F2") == (frozenset({"alt"}), "f2")
    assert parse_shortcut_combo("H") is None
    assert parse_shortcut_combo("") is None
