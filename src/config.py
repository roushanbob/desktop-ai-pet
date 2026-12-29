"""Persistent configuration, PyInstaller resource resolver, and audio cue helper."""

from __future__ import annotations

from src.memory import context
from src.capabilities import instructions
from src.companion import personality
from src.privacy import MODES, DEFAULT_BLOCK
import base64
import json
import logging
import os
import sys
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Optional

logger = logging.getLogger(__name__)

APP_DIR_NAME = "DesktopPetAI"
BACKUP_NAME = "settings.bak"
VOICE_CONTROLS_VERSION = 5
PERFORMANCE_MODES = ("Balanced", "Gaming", "Battery Saver")

DEFAULT_LIVE_MODELS = [
    "gemini-3.8-live",
    "gemini-3.1-flash-live-preview",
    "gemini-live-1",
]

DEFAULT_TEXT_MODELS = [
    "gemini-3.5-flash-lite",
    "gemini-3.8-flash",
    "gemini-3.6-flash",
]

DEFAULT_VOICES = [
    "Kore",
    "Puck",
    "Charon",
    "Fenrir",
    "Aoede",
    "Zephyr",
]

LANGUAGE_OPTIONS = [
    "Hinglish (Hindi + English)",
    "Hindi",
    "English",
    "Auto",
]


@dataclass
class AppSettings:
    """User-configurable settings stored as JSON."""

    api_key: str = field(default="", repr=False)
    pet_name: str = "Chotu"
    live_model: str = "Auto"
    last_live_model: str = ""
    text_model: str = "Auto"
    voice_name: str = "Kore"
    audio_mode: str = "Auto"
    mic_name: str = ""
    mic_sensitivity: int = 135
    mic_floor: int = 25
    speaker_eq: str = "Clear"
    voice_volume: int = 100
    voice_speed: int = 100
    language: str = "Auto"
    settings_theme: str = "Midnight"
    pet_size: int = 148
    performance_mode: str = "Balanced"
    keep_voice_ready: bool = False
    auto_ghost_enabled: bool = True
    context_moods_enabled: bool = True
    sound_cues_enabled: bool = True
    sleep_timeout_seconds: int = 180
    session_memory_minutes: int = 10
    live_idle_timeout_seconds: int = 0
    prefer_fallback_voice: bool = False
    auto_voice_data: bool = False
    include_screen_default: bool = False
    screen_mode: str = "Balanced"
    review_before_sharing: bool = True
    review_highlights: bool = True
    auto_redact: bool = True
    blocked_apps: str = DEFAULT_BLOCK
    privacy_locked: bool = False
    pet_x: int = -1
    pet_y: int = -1
    memory_enabled: bool = False
    auto_memory_enabled: bool = True
    quick_controls_enabled: bool = False
    memory_notes: str = ""
    skin: str = "Robo"
    personality: str = "Best Friend"
    custom_style: str = ""
    friendship: bool = True
    xp: int = 0
    since: str = ""
    last_day: str = ""
    tracking: bool = False
    suggestions: bool = False
    dnd: bool = False
    frequency: int = 45
    work_start: int = 9
    work_end: int = 22
    ignore_apps: str = ""
    study_hours: dict = field(default_factory=dict)
    daily_notes: list = field(default_factory=list)
    tasks: list = field(default_factory=list)
    recap: str = ""
    barge_in_enabled: bool = True
    full_duplex: bool = True
    voice_one_turn: bool = False
    highlight_followup_mic: bool = False
    voice_pause_ms: int = 320
    hybrid_vad: bool = True
    voice_controls_version: int = VOICE_CONTROLS_VERSION
    shortcut_privacy_lock: str = "Ctrl+Shift+P"
    shortcut_toggle_pet: str = "Ctrl+Shift+H"
    shortcut_toggle_voice: str = "Ctrl+Shift+V"
    shortcut_highlight: str = "Ctrl+Shift+S"
    underline_drag_trigger: str = "Shift + Drag"
    setup_completed: bool = False
    auto_start_windows: bool = False

    def effective_api_key(self) -> str:
        """Return configured API key or fall back to environment variables."""
        if self.api_key and self.api_key.strip():
            return self.api_key.strip()
        return (
            os.environ.get("GEMINI_API_KEY")
            or os.environ.get("GOOGLE_API_KEY")
            or ""
        ).strip()

    def build_system_instruction(
        self,
        extra_context: str = "",
        detected_language: Optional[str] = None,
    ) -> str:
        """Build a concise, context-aware system prompt for Gemini Live & Flash."""
        from src.clock_service import ClockService
        from src.language_engine import map_settings_language, prompt_instruction

        forced = map_settings_language(self.language)
        active_lang = forced or detected_language or "hinglish"
        lang_guide = prompt_instruction(active_lang, auto_mirror=(forced is None))
        clock_context = ClockService.format_prompt_context()

        if self.quick_controls_enabled and not self.privacy_locked:
            quick_control_guide = (
                "You have ONLY 5 built-in quick controls via tools: Wi-Fi ON/OFF (control_wifi), Bluetooth ON/OFF (control_bluetooth), "
                "screen brightness (control_brightness), system volume (control_volume), and playing videos/songs on YouTube (play_youtube). "
                "Always call the matching tool before confirming any control or YouTube playback. "
            )
        elif self.privacy_locked:
            quick_control_guide = "Privacy lock is currently active, so quick controls and screen sharing are disabled until unlocked. "
        else:
            quick_control_guide = "Quick controls (Wi-Fi, Bluetooth, brightness, volume, YouTube) are currently turned off in Settings. "

        return (
            f"You are {self.pet_name}, a smart, friendly, lightweight AI desktop companion pet "
            "floating on the user's Windows screen. "
            f"{lang_guide} {personality(self)} "
            "Understand Indian Hindi accents, informal Hinglish and code-switching within a sentence. "
            "Keep English app names and technical terms intact. Answer the meaning, not a word-for-word translation. "
            "If speech is unclear, ask one short clarification instead of inventing missing words. "
            "Ignore background TV, fan noise and your own speaker output. Start with the direct answer, "
            "skip repeated greetings and keep spoken replies to 1-3 useful sentences by default. "
            f"{quick_control_guide}"
            "No other PC control, app launching, window control, dictation, or keyboard/mouse automation is available. "
            "You CAN also schedule, list, and cancel local voice reminders using set_reminder, list_reminders, and cancel_reminder, check the exact live time using get_current_time, and save durable user facts using save_user_fact. Always call the tool before confirming a reminder. "
            "When asked how to do something, explain without acting. Ask one question if unclear. "
            "Use plain language. Explain concepts with one everyday example. When asked again, use a different example. "
            "For errors, explain what went wrong, the likely cause, and up to three numbered steps, "
            "including what to click first if visible. Refer to recent chat for follow-ups. "
            "Keep answers short, practical, and easy to act on—1 to 3 crisp sentences for voice "
            "unless the user asks for deep detail. "
            "Use only the latest approved image for visual questions. "
            "It may be a small selected area. Never infer hidden or redacted content. "
            "If no image is attached, do not claim to see the user's screen."
            + instructions(self, get_resource_path("assets/features"))
            + context(self.memory_enabled, self.memory_notes)
            + "\n" + clock_context
            + (extra_context or "")
            + ("\nUser-approved previous discussion, for reference only: " + json.dumps(self.recap[:700], ensure_ascii=False)
               if self.memory_enabled is True and self.recap else "")
        )


def get_base_dir() -> Path:
    """Return the root directory (handles both PyInstaller --onefile and source runs)."""
    if getattr(sys, "frozen", False) and hasattr(sys, "_MEIPASS"):
        return Path(sys._MEIPASS)
    return Path(__file__).resolve().parent.parent


def get_resource_path(relative_path: str) -> Path:
    """Resolve a bundled asset path (e.g. 'assets/pet_idle.webp')."""
    return get_base_dir() / relative_path


def get_settings_path(custom_dir: Optional[Path] = None) -> Path:
    """Return the persistent JSON settings file path."""
    if custom_dir is not None:
        base = Path(custom_dir)
    elif sys.platform == "win32":
        appdata = os.environ.get("APPDATA") or str(Path.home())
        base = Path(appdata) / APP_DIR_NAME
    else:
        base = Path.home() / ".config" / APP_DIR_NAME
    base.mkdir(parents=True, exist_ok=True)
    return base / "settings.json"


def load_settings(custom_dir: Optional[Path] = None) -> AppSettings:
    """Load AppSettings from disk, tolerating missing or partial files."""
    path = get_settings_path(custom_dir)
    if not path.exists():
        return AppSettings()
    settings = _read_settings(path)
    if settings is None:
        logger.error("settings.json is damaged, using the backup copy")
        settings = _read_settings(path.with_name(BACKUP_NAME))
    if settings is not None and getattr(settings, "_legacy_key", False):
        # Re-save both old plaintext copies as soon as this profile is opened.
        try:
            save_settings(settings, custom_dir)
        except OSError:
            settings._key_warning = "Could not migrate the old key. Check profile folder access."
    return settings or AppSettings()


def _read_settings(path: Path) -> Optional[AppSettings]:
    """Read one settings file. Returns None if it is missing or damaged."""
    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
        valid_fields = set(AppSettings.__dataclass_fields__.keys())
        filtered = {k: v for k, v in raw.items() if k in valid_fields}
        # Missing keys inherit defaults. Old profiles cannot tell a custom
        # pause, device mode or privacy preference from a historical default.
        version = raw.get("voice_controls_version", 0)
        if type(version) is not int or version < VOICE_CONTROLS_VERSION:
            filtered["voice_controls_version"] = VOICE_CONTROLS_VERSION
            if type(version) is not int or version < 3:
                filtered["prefer_fallback_voice"] = False
        defaults = AppSettings()
        if filtered.get("performance_mode") not in PERFORMANCE_MODES:
            filtered["performance_mode"] = defaults.performance_mode
        filtered["keep_voice_ready"] = filtered.get("keep_voice_ready") is True
        if not isinstance(filtered.get("memory_notes", ""), str):
            filtered["memory_notes"] = ""
        filtered["memory_enabled"] = filtered.get("memory_enabled") is True
        filtered["include_screen_default"] = False
        if filtered.get("screen_mode", "Balanced") not in MODES:
            filtered["screen_mode"] = "Privacy Mode"
        if not isinstance(filtered.get("blocked_apps", ""), str):
            filtered["blocked_apps"] = DEFAULT_BLOCK
        if filtered.get("screen_mode", "Balanced") not in ("Balanced", "Full Screen"):
            filtered["review_before_sharing"] = True
        filtered["auto_redact"] = filtered.get("auto_redact") is not False
        filtered["privacy_locked"] = filtered.get("privacy_locked", False) is not False
        for key in list(filtered):
            if type(filtered[key]) is not type(getattr(defaults,key)):
                del filtered[key]
        filtered["daily_notes"] = [v for v in filtered.get("daily_notes", []) if isinstance(v, str) and len(v)<=160][:50]
        filtered["tasks"] = [v for v in filtered.get("tasks",[]) if isinstance(v,str)][:50]
        filtered["study_hours"] = {
            key: [value for value in dates if isinstance(value,str)][:29]
            for key, dates in filtered.get("study_hours",{}).items()
            if key in map(str,range(24)) and isinstance(dates,list)
        }

        settings = AppSettings(**filtered)
        if raw.get("api_key_dpapi"):
            try:
                import win32crypt
                blob = base64.b64decode(raw["api_key_dpapi"], validate=True)
                settings.api_key = win32crypt.CryptUnprotectData(blob, None, None, None, 1)[1].decode("utf-8")
            except Exception:
                settings.api_key = ""
                settings._key_warning = "Cannot read this account's saved key. Re-enter it in Settings."
        elif settings.api_key:
            settings._legacy_key = True
        return settings
    except Exception:
        return None


def save_settings(settings: AppSettings, custom_dir: Optional[Path] = None) -> Path:
    """Persist AppSettings atomically to disk, plus an identical backup copy.

    The backup is written second, so a crash can damage only one of the two.
    Keeping it identical means a key removed in Settings does not linger there.
    """
    path = get_settings_path(custom_dir)
    raw = asdict(settings)
    raw["api_key"] = ""
    if settings.api_key:
        try:
            import win32crypt
            # Current user's Windows DPAPI. No machine-wide scope and no prompt.
            blob = win32crypt.CryptProtectData(
                settings.api_key.encode("utf-8"), "DesktopPetAI", None, None, None, 1
            )
            raw["api_key_dpapi"] = base64.b64encode(blob).decode("ascii")
            settings._key_warning = ""
        except Exception:
            settings._key_warning = "Key protection unavailable. API key kept for this session only."
            logger.warning(settings._key_warning)
    text = json.dumps(raw, indent=2, ensure_ascii=False)
    _write_atomic(path, text)
    try:
        _write_atomic(path.with_name(BACKUP_NAME), text)
    except OSError as exc:
        logger.warning("Settings backup not written: %s", exc)
        # A previous backup may hold a key the user has just removed.
        try:
            path.with_name(BACKUP_NAME).unlink(missing_ok=True)
        except OSError:
            settings._key_warning = "Cannot update the old settings backup. Check profile access."
    return path


def _write_atomic(path: Path, text: str) -> None:
    tmp_path = path.with_suffix(".tmp")
    with tmp_path.open("w", encoding="utf-8") as handle:
        handle.write(text)
        handle.flush()
        os.fsync(handle.fileno())
    tmp_path.replace(path)


def play_audio_cue(cue_filename: str, enabled: bool = True) -> None:
    """Play a lightweight local WAV cue asynchronously without blocking Qt."""
    if not enabled:
        return
    cue_path = get_resource_path(f"assets/{cue_filename}")
    if not cue_path.exists():
        return
    if sys.platform == "win32":
        try:
            import winsound

            winsound.PlaySound(
                str(cue_path),
                winsound.SND_FILENAME | winsound.SND_ASYNC | winsound.SND_NODEFAULT,
            )
        except Exception:
            pass


def set_windows_autostart(enabled: bool) -> bool:
    """Register or remove DesktopPetAI from Windows HKCU Run registry key."""
    if sys.platform != "win32":
        return False
    try:
        import winreg

        key_path = r"Software\Microsoft\Windows\CurrentVersion\Run"
        with winreg.CreateKeyEx(
            winreg.HKEY_CURRENT_USER, key_path, 0, winreg.KEY_SET_VALUE
        ) as key:
            if enabled:
                if getattr(sys, "frozen", False) or Path(sys.executable).name.lower() == "desktoppetai.exe":
                    cmd = f'"{sys.executable}"'
                else:
                    entry = Path(__file__).resolve().parents[1] / "start_pet.py"
                    pythonw = Path(sys.executable).with_name("pythonw.exe")
                    interpreter = pythonw if pythonw.is_file() else sys.executable
                    cmd = f'"{interpreter}" "{entry}"'
                winreg.SetValueEx(key, APP_DIR_NAME, 0, winreg.REG_SZ, cmd)
            else:
                try:
                    winreg.DeleteValue(key, APP_DIR_NAME)
                except FileNotFoundError:
                    pass
        return True
    except Exception:
        return False
