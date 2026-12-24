"""Tests for scoped quick controls: Wi-Fi, Bluetooth, Brightness, Volume, YouTube play, and safety guards."""

from pathlib import Path
from types import SimpleNamespace

from src.brain_db import BrainDB
from src.config import AppSettings
from src.quick_controls import _clamp_percent, extract_top_youtube_video, play_youtube
from src.tools_registry import LIVE_TOOL_DECLARATIONS, ToolExecutor


class FakeControls:
    def __init__(self):
        self.calls = []

    def control_volume(self, action="get", level=None):
        self.calls.append(("volume", action, level))
        return {"ok": True, "level": 70 if level is None else _clamp_percent(level), "muted": action == "mute"}

    def control_brightness(self, action="get", level=None):
        self.calls.append(("brightness", action, level))
        return {"ok": True, "level": 60 if level is None else _clamp_percent(level)}

    def control_wifi(self, state="status"):
        self.calls.append(("wifi", state))
        return {"ok": True, "radio": "wifi", "state": state}

    def control_bluetooth(self, state="status"):
        self.calls.append(("bluetooth", state))
        return {"ok": True, "radio": "bluetooth", "state": state}

    def play_youtube(self, query=""):
        self.calls.append(("youtube", query))
        return {"ok": True, "query": query, "video_id": "dQw4w9WgXcQ", "url": "https://www.youtube.com/watch?v=dQw4w9WgXcQ"}


def test_all_five_quick_controls_dispatch_and_guards(tmp_path):
    db = BrainDB(custom_dir=tmp_path)
    try:
        fake = FakeControls()
        settings = AppSettings(quick_controls_enabled=True, privacy_locked=False)
        executor = ToolExecutor(db, settings=settings, controls_module=fake)

        # Verify all 5 tools are declared for Gemini Live & Flash
        names = {d["name"] for d in LIVE_TOOL_DECLARATIONS}
        assert {"control_volume", "control_brightness", "control_wifi", "control_bluetooth", "play_youtube"} <= names

        assert executor.execute("control_volume", {"action": "set", "level": 80})["level"] == 80
        assert executor.execute("control_brightness", {"action": "set", "level": 150})["level"] == 100
        assert executor.execute("control_wifi", {"state": "off"})["state"] == "off"
        assert executor.execute("control_bluetooth", {"state": "on"})["state"] == "on"
        yt = executor.execute("play_youtube", {"query": "Kesariya Arijit Singh"})
        assert yt["ok"] is True and "youtube.com/watch?v=" in yt["url"]

        # Privacy lock blocks all 5 controls
        executor.update_settings(AppSettings(quick_controls_enabled=True, privacy_locked=True))
        res_locked = executor.execute("control_volume", {"action": "mute"})
        assert res_locked["ok"] is False and "Privacy lock" in res_locked["error"]

        # Settings toggle OFF blocks all 5 controls
        executor.update_settings(AppSettings(quick_controls_enabled=False, privacy_locked=False))
        res_disabled = executor.execute("play_youtube", {"query": "lo-fi beats"})
        assert res_disabled["ok"] is False and "disabled" in res_disabled["error"]
    finally:
        db.close()


def test_youtube_html_extraction_and_fallback():
    sample_html = (
        '{"videoRenderer":{"videoId":"BddP6PYo2gs","title":{"runs":[{"text":"Kesariya - Brahmāstra"}]}}}'
    )
    vid, title = extract_top_youtube_video(sample_html)
    assert vid == "BddP6PYo2gs"
    assert title == "Kesariya - Brahmāstra"

    opened = []
    res = play_youtube(
        "Kesariya song",
        open_browser=True,
        fetch_html_fn=lambda _url: sample_html,
        open_url_fn=lambda u: opened.append(u),
    )
    assert res["ok"] is True and res["fallback_search"] is False
    assert opened == ["https://www.youtube.com/watch?v=BddP6PYo2gs"]

    # Fallback to search page when HTML fetch fails
    opened.clear()
    def _boom(_url):
        raise OSError("offline")
    res_fb = play_youtube("Python tutorial", open_browser=True, fetch_html_fn=_boom, open_url_fn=lambda u: opened.append(u))
    assert res_fb["ok"] is True and res_fb["fallback_search"] is True
    assert opened == ["https://www.youtube.com/results?search_query=Python+tutorial"]


def test_no_sendinput_or_forbidden_pc_control_modules():
    src_dir = Path("src")
    all_code = "\n".join(p.read_text(encoding="utf-8") for p in src_dir.glob("*.py"))
    assert "SendInput" not in all_code
    for forbidden in ("pc_control.py", "automation.py", "voice_typing.py"):
        assert not (src_dir / forbidden).exists()
