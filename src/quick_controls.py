"""Scoped quick controls: Wi-Fi, Bluetooth, Brightness, Volume, and YouTube playback (no keyboard simulation)."""

from __future__ import annotations

import logging
import re
import subprocess
import sys
import threading
import urllib.parse
import urllib.request
import webbrowser
from typing import Any, Callable, Dict, Optional, Tuple

logger = logging.getLogger(__name__)

_YOUTUBE_VIDEO_ID_RE = re.compile(r'"videoId"\s*:\s*"([A-Za-z0-9_-]{11})"')
_YOUTUBE_TITLE_RE = re.compile(r'"videoId"\s*:\s*"([A-Za-z0-9_-]{11})".{0,400}?"title"\s*:\s*\{"runs"\s*:\s*\[\{"text"\s*:\s*"([^"]{1,160})"')


def _clamp_percent(value: Any, default: int = 50) -> int:
    try:
        num = int(round(float(value)))
    except (TypeError, ValueError):
        return default
    return max(0, min(100, num))


def _run_powershell(script: str, timeout: float = 12.0) -> Tuple[int, str, str]:
    if sys.platform != "win32":
        return 1, "", "Windows-only control"
    flags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
    proc = subprocess.run(
        ["powershell.exe", "-NoProfile", "-NonInteractive", "-Command", script],
        capture_output=True,
        text=True,
        timeout=timeout,
        creationflags=flags,
    )
    return proc.returncode, (proc.stdout or "").strip(), (proc.stderr or "").strip()


# ---------------------------------------------------------------------------
# 1. Volume Control (Windows Core Audio via pycaw — no Admin, no keyboard simulation)
# ---------------------------------------------------------------------------

def _get_pycaw_endpoint():
    from ctypes import POINTER, cast
    from comtypes import CLSCTX_ALL
    from pycaw.pycaw import AudioUtilities, IAudioEndpointVolume

    devices = AudioUtilities.GetSpeakers()
    interface = devices.Activate(IAudioEndpointVolume._iid_, CLSCTX_ALL, None)
    return cast(interface, POINTER(IAudioEndpointVolume))


def control_volume(action: str = "get", level: Optional[int] = None, step: int = 10) -> Dict[str, Any]:
    """Full system volume control: get, set (0-100), up, down, mute, unmute."""
    act = (action or "get").strip().lower()
    if act not in ("get", "set", "up", "down", "mute", "unmute"):
        return {"ok": False, "error": f"Unsupported volume action: {act}"}
    if sys.platform != "win32":
        return {"ok": False, "error": "Volume control is supported on Windows."}

    try:
        endpoint = _get_pycaw_endpoint()
        cur_pct = int(round(endpoint.GetMasterVolumeLevelScalar() * 100.0))
        muted = bool(endpoint.GetMute())

        if act == "get":
            return {"ok": True, "level": cur_pct, "muted": muted}
        if act == "mute":
            endpoint.SetMute(1, None)
            return {"ok": True, "level": cur_pct, "muted": True}
        if act == "unmute":
            endpoint.SetMute(0, None)
            return {"ok": True, "level": cur_pct, "muted": False}

        if act == "set":
            target = _clamp_percent(level, default=cur_pct)
        elif act == "up":
            delta = _clamp_percent(step, default=10) if level is None else _clamp_percent(level, default=10)
            target = min(100, cur_pct + max(1, delta))
        else:  # down
            delta = _clamp_percent(step, default=10) if level is None else _clamp_percent(level, default=10)
            target = max(0, cur_pct - max(1, delta))

        endpoint.SetMute(0, None)
        endpoint.SetMasterVolumeLevelScalar(target / 100.0, None)
        return {"ok": True, "level": target, "muted": False}
    except ImportError:
        return {"ok": False, "error": "Install pycaw on Windows for volume control (pip install pycaw)."}
    except Exception as exc:
        logger.warning("Volume control failed: %s", exc)
        return {"ok": False, "error": f"Volume control failed: {exc}"}


# ---------------------------------------------------------------------------
# 2. Brightness Control (screen-brightness-control + WMI fallback, no Admin)
# ---------------------------------------------------------------------------

def _wmi_get_brightness() -> Optional[int]:
    code, out, _ = _run_powershell(
        "(Get-CimInstance -Namespace root/WMI -ClassName WmiMonitorBrightness | Select-Object -First 1).CurrentBrightness"
    )
    if code == 0 and out.isdigit():
        return _clamp_percent(int(out))
    return None


def _wmi_set_brightness(target: int) -> bool:
    code, _, _ = _run_powershell(
        f"(Get-WmiObject -Namespace root/WMI -Class WmiMonitorBrightnessMethods).WmiSetBrightness(1, {int(target)})"
    )
    return code == 0


def control_brightness(action: str = "get", level: Optional[int] = None, step: int = 10) -> Dict[str, Any]:
    """Full display brightness control: get, set (0-100), up, down."""
    act = (action or "get").strip().lower()
    if act not in ("get", "set", "up", "down"):
        return {"ok": False, "error": f"Unsupported brightness action: {act}"}
    if sys.platform != "win32":
        return {"ok": False, "error": "Brightness control is supported on Windows."}

    try:
        import screen_brightness_control as sbc

        current_list = sbc.get_brightness()
        cur_pct = _clamp_percent(current_list[0] if isinstance(current_list, list) and current_list else current_list)
        if act == "get":
            return {"ok": True, "level": cur_pct}
        if act == "set":
            target = _clamp_percent(level, default=cur_pct)
        elif act == "up":
            delta = _clamp_percent(step, default=10) if level is None else _clamp_percent(level, default=10)
            target = min(100, cur_pct + max(1, delta))
        else:
            delta = _clamp_percent(step, default=10) if level is None else _clamp_percent(level, default=10)
            target = max(0, cur_pct - max(1, delta))
        sbc.set_brightness(target)
        return {"ok": True, "level": target}
    except Exception:
        # Fallback to Windows WMI (laptop internal display)
        cur_pct = _wmi_get_brightness()
        if act == "get":
            if cur_pct is None:
                return {"ok": False, "error": "Could not read display brightness."}
            return {"ok": True, "level": cur_pct}
        base = cur_pct if cur_pct is not None else 50
        if act == "set":
            target = _clamp_percent(level, default=base)
        elif act == "up":
            delta = _clamp_percent(step, default=10) if level is None else _clamp_percent(level, default=10)
            target = min(100, base + max(1, delta))
        else:
            delta = _clamp_percent(step, default=10) if level is None else _clamp_percent(level, default=10)
            target = max(0, base - max(1, delta))
        if _wmi_set_brightness(target):
            return {"ok": True, "level": target}
        return {"ok": False, "error": "Brightness control failed on this display."}


# ---------------------------------------------------------------------------
# 3 & 4. Wi-Fi & Bluetooth ON/OFF via Windows WinRT Radio API (no Admin)
# ---------------------------------------------------------------------------

def _winrt_radio_script(kind: str, desired: str) -> str:
    # kind: 'WiFi' or 'Bluetooth'; desired: 'On', 'Off', or 'Status'
    return (
        "$ErrorActionPreference='Stop';"
        "Add-Type -AssemblyName System.Runtime.WindowsRuntime;"
        "$asTaskGeneric = ([System.WindowsRuntimeSystemExtensions].GetMethods() | "
        "Where-Object { $_.Name -eq 'AsTask' -and $_.GetParameters().Count -eq 1 -and $_.GetParameters()[0].ParameterType.Name -eq 'IAsyncOperation`1' })[0];"
        "Function Await($WinRtTask, $ResultType) { "
        "$asTask = $asTaskGeneric.MakeGenericMethod($ResultType); "
        "$netTask = $asTask.Invoke($null, @($WinRtTask)); "
        "$netTask.Wait(-1) | Out-Null; $netTask.Result };"
        "[Windows.Devices.Radios.Radio,Windows.System.Devices,ContentType=WindowsRuntime] | Out-Null;"
        "[Windows.Devices.Radios.RadioAccessStatus,Windows.System.Devices,ContentType=WindowsRuntime] | Out-Null;"
        "[Windows.Devices.Radios.RadioState,Windows.System.Devices,ContentType=WindowsRuntime] | Out-Null;"
        "Await ([Windows.Devices.Radios.Radio]::RequestAccessAsync()) ([Windows.Devices.Radios.RadioAccessStatus]) | Out-Null;"
        "$radios = Await ([Windows.Devices.Radios.Radio]::GetRadiosAsync()) ([System.Collections.Generic.IReadOnlyList[Windows.Devices.Radios.Radio]]);"
        f"$radio = $radios | Where-Object {{ $_.Kind -eq '{kind}' }} | Select-Object -First 1;"
        f"if (-not $radio) {{ Write-Output 'NOT_FOUND'; exit 2 }};"
        + (
            "Write-Output $radio.State.ToString();"
            if desired == "Status"
            else (
                f"Await ($radio.SetStateAsync([Windows.Devices.Radios.RadioState]::{desired})) "
                "([Windows.Devices.Radios.RadioAccessStatus]) | Out-Null;"
                "Write-Output $radio.State.ToString();"
            )
        )
    )


def _control_radio(kind: str, state: str, delay_off_seconds: float = 0.0) -> Dict[str, Any]:
    st = (state or "status").strip().lower()
    if st not in ("on", "off", "status"):
        return {"ok": False, "error": f"State must be 'on', 'off', or 'status', got '{state}'."}
    if sys.platform != "win32":
        return {"ok": False, "error": f"{kind} control is supported on Windows."}

    desired = {"on": "On", "off": "Off", "status": "Status"}[st]
    script = _winrt_radio_script(kind, desired)

    if st == "off" and delay_off_seconds > 0:
        def _delayed_off():
            try:
                _run_powershell(script, timeout=12.0)
            except Exception as exc:
                logger.warning("Delayed %s OFF failed: %s", kind, exc)

        threading.Timer(delay_off_seconds, _delayed_off).start()
        return {"ok": True, "radio": kind.lower(), "state": "off", "scheduled_delay_seconds": delay_off_seconds}

    try:
        code, out, err = _run_powershell(script, timeout=12.0)
        if code == 2 or "NOT_FOUND" in out:
            return {"ok": False, "error": f"No {kind} adapter found on this PC."}
        if code != 0:
            return {"ok": False, "error": err or f"Failed to change {kind} state."}
        return {"ok": True, "radio": kind.lower(), "state": out.strip().lower() or st}
    except Exception as exc:
        logger.warning("%s radio control failed: %s", kind, exc)
        return {"ok": False, "error": f"{kind} control failed: {exc}"}


def control_bluetooth(state: str = "status") -> Dict[str, Any]:
    """Turn Windows Bluetooth ON, OFF, or query status (no Admin required)."""
    return _control_radio("Bluetooth", state, delay_off_seconds=0.0)


def control_wifi(state: str = "status", delay_off_seconds: float = 1.5) -> Dict[str, Any]:
    """Turn Windows Wi-Fi ON, OFF (with short delay so voice reply finishes), or query status."""
    return _control_radio("WiFi", state, delay_off_seconds=delay_off_seconds)


# ---------------------------------------------------------------------------
# 5. YouTube Play Anything Spoken (Top Video Direct Playback)
# ---------------------------------------------------------------------------

def extract_top_youtube_video(html: str) -> Tuple[Optional[str], Optional[str]]:
    """Extract the top (video_id, title) pair from YouTube search HTML."""
    if not html:
        return None, None
    title_match = _YOUTUBE_TITLE_RE.search(html)
    if title_match:
        return title_match.group(1), title_match.group(2)
    vid_match = _YOUTUBE_VIDEO_ID_RE.search(html)
    if vid_match:
        return vid_match.group(1), None
    return None, None


def play_youtube(
    query: str,
    open_browser: bool = True,
    fetch_html_fn: Optional[Callable[[str], str]] = None,
    open_url_fn: Optional[Callable[[str], Any]] = None,
) -> Dict[str, Any]:
    """Search YouTube for the spoken query and play the top matching video in the default browser."""
    clean = " ".join((query or "").split())
    if not clean:
        return {"ok": False, "error": "Please tell me what to play on YouTube."}

    encoded = urllib.parse.quote_plus(clean)
    search_url = f"https://www.youtube.com/results?search_query={encoded}"
    opener = open_url_fn or webbrowser.open

    video_id: Optional[str] = None
    title: Optional[str] = None
    try:
        if fetch_html_fn is not None:
            html = fetch_html_fn(search_url)
        else:
            req = urllib.request.Request(
                search_url,
                headers={"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36"},
            )
            with urllib.request.urlopen(req, timeout=6.0) as resp:
                html = resp.read().decode("utf-8", errors="ignore")
        video_id, title = extract_top_youtube_video(html)
    except Exception as exc:
        logger.debug("YouTube search lookup failed, opening search page: %s", exc)

    if video_id:
        watch_url = f"https://www.youtube.com/watch?v={video_id}"
        if open_browser:
            opener(watch_url)
        return {
            "ok": True,
            "query": clean,
            "video_id": video_id,
            "title": title or clean,
            "url": watch_url,
            "fallback_search": False,
        }

    if open_browser:
        opener(search_url)
    return {
        "ok": True,
        "query": clean,
        "video_id": None,
        "title": clean,
        "url": search_url,
        "fallback_search": True,
    }
