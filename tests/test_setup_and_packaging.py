"""Unit tests for First-Time Setup Wizard, Futuristic Launch Animation, and Installer Packaging."""

from __future__ import annotations

import ast
import wave
from pathlib import Path

from src.config import AppSettings, get_base_dir, load_settings, save_settings


def test_setup_and_autostart_settings_persist(tmp_path: Path):
    default_s = AppSettings()
    assert default_s.setup_completed is False
    assert default_s.auto_start_windows is False

    custom = AppSettings(
        pet_name="Nova",
        setup_completed=True,
        auto_start_windows=True,
    )
    save_settings(custom, custom_dir=tmp_path)
    loaded = load_settings(custom_dir=tmp_path)
    assert loaded.pet_name == "Nova"
    assert loaded.setup_completed is True
    assert loaded.auto_start_windows is True


def test_futuristic_boot_wav_asset_integrity():
    wav_path = get_base_dir() / "assets" / "cue_boot_futuristic.wav"
    assert wav_path.is_file()
    with wave.open(str(wav_path), "rb") as wf:
        assert wf.getnchannels() == 1
        assert wf.getsampwidth() == 2
        dur = wf.getnframes() / float(wf.getframerate())
        assert dur >= 1.5


def test_setup_wizard_and_launch_animation_symbols():
    base = get_base_dir()
    wiz_tree = ast.parse((base / "src" / "setup_wizard.py").read_text(encoding="utf-8"))
    anim_tree = ast.parse((base / "src" / "launch_animation.py").read_text(encoding="utf-8"))

    wiz_classes = {n.name: n for n in wiz_tree.body if isinstance(n, ast.ClassDef)}
    assert "SetupWizardDialog" in wiz_classes
    wiz_methods = {n.name for n in wiz_classes["SetupWizardDialog"].body if isinstance(n, ast.FunctionDef)}
    assert "build_settings" in wiz_methods

    anim_classes = {n.name: n for n in anim_tree.body if isinstance(n, ast.ClassDef)}
    assert "FuturisticLaunchOverlay" in anim_classes
    anim_methods = {n.name for n in anim_classes["FuturisticLaunchOverlay"].body if isinstance(n, ast.FunctionDef)}
    assert "start" in anim_methods and "paintEvent" in anim_methods


def test_installer_and_github_release_workflow_present():
    base = get_base_dir()
    iss = (base / "build" / "installer.iss").read_text(encoding="utf-8")
    dl = (base / "build" / "download_whisper_tiny.py").read_text(encoding="utf-8")
    wf = (base / ".github" / "workflows" / "build-exe.yml").read_text(encoding="utf-8")

    assert "DesktopPetAI-Setup" in iss and "postinstall" in iss
    assert "Systran/faster-whisper-tiny" in dl
    assert "download_whisper_tiny.py" in wf
    assert "ISCC.exe" in wf
    assert "DesktopPetAI-Setup.exe" in wf
    assert "action-gh-release" in wf
