"""Memory, rendering, audio and local OCR lifecycle regressions."""
import json
import os
import subprocess
import sys
import time
from pathlib import Path
from unittest.mock import Mock

import pytest
from PIL import Image, ImageDraw, ImageFont
from PySide6.QtWidgets import QApplication

from src import config, main, ocr_worker, privacy, performance, underline_monitor
from src.config import AppSettings
from src.pet_window import PetWindow


@pytest.fixture
def app():
    return QApplication.instance() or QApplication([])


@pytest.fixture
def owner(app, monkeypatch):
    monkeypatch.setattr(main, "load_settings", AppSettings)
    instance = main.DesktopPetApp(app)
    yield instance
    instance.shutdown()


def test_clean_launch_and_settings_do_not_load_voice(tmp_path):
    code = """
import sys
from src import main, config
from src.onboarding_wizard import OnboardingWizard
app = main.QApplication([])
owner = main.DesktopPetApp(app)
owner._configure_voice_standby()
owner._pet.show()
app.processEvents()
dlg = main.SettingsDialog(config.AppSettings())
wiz = OnboardingWizard(config.AppSettings())
assert owner.live._warmup.slot is None
assert not any(m in sys.modules for m in ('scipy.signal', 'livekit.rtc', 'google.genai', 'rapidocr'))
wiz.close()
dlg.close()
owner.shutdown()
"""
    subprocess.run([sys.executable, "-B", "-c", code],
                   cwd=Path(__file__).resolve().parents[1], check=True, timeout=50)


@pytest.mark.parametrize("mode", config.PERFORMANCE_MODES)
def test_saved_performance_choices(owner, mode, tmp_path):
    dlg = main.SettingsDialog(AppSettings(mic_name="Disconnected device", auto_ghost_enabled=False,
                                          keep_voice_ready=True, speaker_eq="Warm"))
    dlg.performance_mode.setCurrentText(mode)
    assert dlg.keep_voice_ready.isEnabled() == (mode == "Balanced")
    assert dlg.auto_ghost.isEnabled() == (mode != "Gaming")
    s = dlg.build_updated_settings()
    dlg.close()
    config.save_settings(s, tmp_path)
    result = config.load_settings(tmp_path)
    assert result.performance_mode == mode and result.keep_voice_ready
    assert result.mic_name == "Disconnected device" and result.speaker_eq == "Warm"
    owner._apply_settings(result)
    assert owner.ghost_monitor._auto_ghost_enabled == (mode == "Gaming")
    assert not result.auto_ghost_enabled
    assert owner._pet._sprite_canvas.performance_mode == mode
    assert not owner.live.is_active()


def test_bad_and_legacy_settings_keep_existing_voice_choices(tmp_path):
    for extra in ({}, {"keep_voice_ready": "yes", "performance_mode": "other"}):
        (tmp_path / "settings.json").write_text(json.dumps(dict(extra, voice_speed=90, skin="Robo")))
        s = config.load_settings(tmp_path)
        assert not s.keep_voice_ready and s.performance_mode == "Balanced"
        assert s.voice_speed == 90


def test_voice_standby_and_switching(owner, monkeypatch):
    prepare = Mock()
    monkeypatch.setattr(owner.live._warmup, "prepare", prepare)
    owner._configure_voice_standby()
    prepare.assert_not_called()
    owner._settings.keep_voice_ready = True
    owner._configure_voice_standby()
    prepare.assert_called_once()
    assert owner.live._preloading
    owner._settings.performance_mode = "Gaming"
    owner._configure_voice_standby()
    assert not owner.live._preloading
    assert not owner.live._warmup.closed
    owner._settings.performance_mode = "Balanced"
    owner._configure_voice_standby()
    assert prepare.call_count == 2


def test_hidden_cache_does_not_return_until_shown(owner, app):
    p = owner._pet
    p.show()
    app.processEvents()
    p.set_core_state("thinking")
    assert p._movies
    p.hide()
    assert p._release_timer.isActive()
    p._release_hidden_movies()
    p.set_core_state("speaking")
    assert not p._movies and p._sprite_canvas._movie is None
    assert not p._sprite_canvas._anim_timer.isActive()
    p.show()
    app.processEvents()
    assert p._resolve_sprite_key() == "speaking"
    assert p._sprite_canvas._movie.isValid() and p._sprite_canvas._anim_timer.isActive()
    assert not p._release_timer.isActive()
    p._release_hidden_movies()
    assert p._movies


def test_render_schedule_and_cycle(app):
    import benchmark
    pet = PetWindow()
    pet.show()
    for mode in config.PERFORMANCE_MODES:
        pet.set_performance_mode(mode)
        canvas = pet._sprite_canvas
        for key in ("coding", "surprised", "thinking", "listening", "speaking", "dragging", "sleep", "idle"):
            benchmark.show_state(pet, key)
            assert pet._resolve_sprite_key() == key
            assert len(pet._movies) <= 2
        assert not pet._is_sleeping
        canvas.hovered = False
        assert canvas._target_interval_ms() == {"Gaming": 180, "Battery Saver": 240, "Balanced": 100}[mode]
    pet.close()


def test_polling_pauses_and_resumes(app, monkeypatch):
    monitor = underline_monitor.DirectUnderlineMonitor()
    monkeypatch.setattr(sys, "platform", "win32")
    monitor.start()
    assert monitor._timer.isActive()
    monitor.configure("Shift + Drag", locked=True)
    assert not monitor._timer.isActive()
    monitor.configure("Disabled", locked=False)
    assert not monitor._timer.isActive()
    monitor.configure("Shift + Drag")
    monitor.set_activity("Battery Saver", True)
    assert monitor._timer.isActive() and monitor._timer.interval() == 200
    monitor._dragging = True
    monitor._timer.setInterval(8)
    monitor.set_activity("Gaming", False)
    assert monitor._timer.interval() == 8
    monitor.stop()
    monitor.configure("Shift + Drag")
    assert not monitor._timer.isActive()


def test_limit_only_sets_a_default(monkeypatch):
    monkeypatch.delenv("OPENBLAS_NUM_THREADS", raising=False)
    performance.limit_worker_threads()
    assert os.environ["OPENBLAS_NUM_THREADS"] == "1"
    assert os.environ["MKL_NUM_THREADS"] == "1"
    assert os.environ["OMP_NUM_THREADS"] == "1"
    assert os.environ["NUMEXPR_NUM_THREADS"] == "1"
    monkeypatch.setenv("OPENBLAS_NUM_THREADS", "3")
    performance.limit_worker_threads()
    assert os.environ["OPENBLAS_NUM_THREADS"] == "3"


def test_ocr_reuse_and_idle_exit(monkeypatch):
    ocr_worker.close()
    monkeypatch.setattr(ocr_worker, "_IDLE_SECONDS", 1.0)
    demo = Image.new("RGB", (900, 300), "white")
    try:
        font = ImageFont.truetype("DejaVuSans.ttf", 36)
    except OSError:
        font = ImageFont.truetype("arial.ttf", 36)
    ImageDraw.Draw(demo).text((45, 45), "Email: demo@example.org", font=font, fill="black")
    try:
        assert privacy.local_scan(demo.copy()) >= 1
        worker = ocr_worker._process
        assert worker and worker.poll() is None
        assert privacy.local_scan(demo.copy()) >= 1
        assert ocr_worker._process is worker
        assert privacy._OCR_ENGINE is None
        deadline = time.monotonic() + 8
        while ocr_worker._process is not None and time.monotonic() < deadline:
            time.sleep(.05)
        assert ocr_worker._process is None
        assert worker.wait(timeout=5) == 0
    finally:
        ocr_worker.close()


def test_all_skins_and_states_still_animate(app):
    from src.companion import SKINS, STATES
    from benchmark import show_state
    pet = PetWindow()
    pet.show()
    for skin in SKINS:
        pet.set_companion(skin, 1)
        for state in STATES:
            show_state(pet, state)
            app.processEvents()
            movie = pet._sprite_canvas._movie
            assert movie.frameCount() > 1
            assert not movie.currentPixmap().isNull()
            assert len(pet._movies) <= 2
    pet.close()


def test_ocr_failure_recovers_and_credentials_stay_out_of_helper(monkeypatch):
    import io
    ocr_worker.close()
    monkeypatch.setenv("GOOGLE_API_KEY", "example")
    monkeypatch.setenv("GEMINI_API_KEY", "example")
    worker = Mock()
    worker.stdin = io.BytesIO()
    worker.stdout = io.BytesIO(b"null\n")
    spawn = Mock(return_value=worker)
    monkeypatch.setattr(ocr_worker.subprocess, "Popen", spawn)
    image = Image.new("RGB", (30, 40), "white")
    with pytest.raises(ValueError):
        privacy.local_scan(image)
    assert ocr_worker._process is None
    assert image.getpixel((0, 0)) == (255, 255, 255)
    assert "GOOGLE_API_KEY" not in spawn.call_args.kwargs["env"]
    assert "GEMINI_API_KEY" not in spawn.call_args.kwargs["env"]
    assert worker.stdin.closed and worker.stdout.closed
