"""Safe, whitelisted Windows Basic PC Control with Hinglish + English command parser."""

from __future__ import annotations

import ctypes
from src import pc_plus
import datetime as dt
import difflib
import json
import os
import re
import subprocess
import sys
import threading
import time
import urllib.parse
import urllib.request
import webbrowser
from dataclasses import dataclass
from pathlib import Path
from typing import Callable, Dict, List, Optional, Tuple


@dataclass(frozen=True)
class PCAction:
    kind: str  # open_app | open_url | search_web | search_youtube | volume | media | window | lock | screenshot | status
    target: str = ""
    label: str = ""
    needs_confirm: bool = False


# Strictly whitelisted safe Windows apps (no arbitrary shell execution)
APP_ALIASES: Dict[str, Tuple[str, str]] = {
    "chrome": ("Google Chrome", "chrome"),
    "google chrome": ("Google Chrome", "chrome"),
    "browser": ("Google Chrome", "chrome"),
    "edge": ("Microsoft Edge", "msedge"),
    "microsoft edge": ("Microsoft Edge", "msedge"),
    "notepad": ("Notepad", "notepad.exe"),
    "calculator": ("Calculator", "calc.exe"),
    "calc": ("Calculator", "calc.exe"),
    "explorer": ("File Explorer", "explorer.exe"),
    "file explorer": ("File Explorer", "explorer.exe"),
    "files": ("File Explorer", "explorer.exe"),
    "my computer": ("File Explorer", "explorer.exe"),
    "vscode": ("VS Code", "code"),
    "vs code": ("VS Code", "code"),
    "visual studio code": ("VS Code", "code"),
    "code": ("VS Code", "code"),
    "cmd": ("Command Prompt", "cmd.exe"),
    "command prompt": ("Command Prompt", "cmd.exe"),
    "terminal": ("Windows Terminal", "wt.exe"),
    "powershell": ("PowerShell", "powershell.exe"),
    "paint": ("Paint", "mspaint.exe"),
    "settings": ("Windows Settings", "ms-settings:"),
    "task manager": ("Task Manager", "taskmgr.exe"),
    "spotify": ("Spotify", "spotify:"),
    "whatsapp": ("WhatsApp", "whatsapp:"),
}

SITE_ALIASES: Dict[str, Tuple[str, str]] = {
    "youtube": ("YouTube", "https://www.youtube.com"),
    "yt": ("YouTube", "https://www.youtube.com"),
    "google": ("Google", "https://www.google.com"),
    "gmail": ("Gmail", "https://mail.google.com"),
    "github": ("GitHub", "https://github.com"),
    "chatgpt": ("ChatGPT", "https://chatgpt.com"),
    "gemini": ("Gemini", "https://gemini.google.com"),
    "instagram": ("Instagram", "https://www.instagram.com"),
    "linkedin": ("LinkedIn", "https://www.linkedin.com"),
}

FOLDER_ALIASES: Dict[str, Tuple[str, str]] = {
    "downloads": ("Downloads", "Downloads"),
    "download": ("Downloads", "Downloads"),
    "downloads folder": ("Downloads", "Downloads"),
    "desktop": ("Desktop", "Desktop"),
    "desktop folder": ("Desktop", "Desktop"),
    "documents": ("Documents", "Documents"),
    "documents folder": ("Documents", "Documents"),
    "pictures": ("Pictures", "Pictures"),
    "pictures folder": ("Pictures", "Pictures"),
    "music": ("Music", "Music"),
    "videos": ("Videos", "Videos"),
}

# Windows Virtual-Key codes for media & volume control
VK_VOLUME_MUTE = 0xAD
VK_VOLUME_DOWN = 0xAE
VK_VOLUME_UP = 0xAF
VK_MEDIA_NEXT_TRACK = 0xB0
VK_MEDIA_PREV_TRACK = 0xB1
VK_MEDIA_PLAY_PAUSE = 0xB3


_DEVANAGARI_MAP = (
    ("स्क्रीनशॉट्स", "screenshot"),
    ("स्क्रीनशॉट", "screenshot"),
    ("स्क्रीन शॉट", "screenshot"),
    ("स्क्रीनशॉर्ट", "screenshot"),
    ("स्क्रीन शॉर्ट", "screenshot"),
    ("क्रोम", "chrome"),
    ("नोटपैड", "notepad"),
    ("कैलकुलेटर", "calculator"),
    ("यूट्यूब", "youtube"),
    ("गूगल", "google"),
    ("व्हाट्सएप", "whatsapp"),
    ("स्पॉटिफाई", "spotify"),
    ("डाउनलोड्स", "downloads"),
    ("डाउनलोड", "downloads"),
    ("डेस्कटॉप", "desktop"),
    ("डॉक्यूमेंट्स", "documents"),
    ("वॉल्यूम", "volume"),
    ("आवाज", "awaaz"),
    ("आवाज़", "awaaz"),
    ("बैटरी", "battery"),
    ("टाइम", "time"),
    ("समय", "time"),
    ("तारीख", "date"),
    ("डेट", "date"),
    ("वाई-फाई", "wifi"),
    ("वाईफाई", "wifi"),
    ("वाइफाई", "wifi"),
    ("ब्लूटूथ", "bluetooth"),
    ("ब्राइटनेस", "brightness"),
    ("शटडाउन", "shutdown"),
    ("रीस्टार्ट", "restart"),
    ("लैपटॉप", "laptop"),
    ("कंप्यूटर", "computer"),
    ("पीसी", "pc"),
    ("डीजे", "dj"),
    ("म्यूजिक", "music"),
    ("गाना", "song"),
    ("सॉन्ग", "song"),
    ("वीडियो", "video"),
    ("सर्च करो", "search karo"),
    ("सर्च", "search"),
    ("ढूंढो", "search karo"),
    ("प्ले कर दो", "play kar do"),
    ("प्ले करो", "play karo"),
    ("प्ले", "play"),
    ("चला दो", "chala do"),
    ("चलाओ", "chalao"),
    ("बजा दो", "bajao"),
    ("बजाओ", "bajao"),
    ("खोल दो", "kholo"),
    ("खोलो", "kholo"),
    ("बढ़ा दो", "badhao"),
    ("बढ़ाओ", "badhao"),
    ("कम कर दो", "kam karo"),
    ("कम करो", "kam"),
    ("घटाओ", "kam"),
    ("म्यूट", "mute"),
    ("ले लो", "lelo"),
    ("लेना", "lena"),
    ("लो", "lo"),
    ("रोको", "roko"),
    ("पॉज़", "pause"),
    ("लॉक कर दो", "lock karo"),
    ("लॉक करो", "lock karo"),
    ("चालू कर दो", "on karo"),
    ("चालू करो", "on karo"),
    ("चालू", "on"),
    ("ऑन कर दो", "on karo"),
    ("ऑन करो", "on karo"),
    ("ऑन", "on"),
    ("ऑफ कर दो", "off karo"),
    ("ऑफ करो", "off karo"),
    ("ऑफ", "off"),
    ("बंद कर दो", "band karo"),
    ("बंद करो", "band karo"),
    ("बंद", "band"),
    ("टाइप कर दो", "type karo"),
    ("टाइप करो", "type karo"),
    ("टाइप", "type"),
    ("लिख दो", "likho"),
    ("लिखो", "likho"),
    ("कर दो", "kar do"),
    ("करो", "karo"),
    ("पर", "pe"),
    ("पे", "pe"),
    ("में", "me"),
    ("मे", "me"),
    ("क्या हुआ", "kya hua"),
    ("बताओ", "batao"),
    ("कितनी", "kitni"),
    ("कितना", "kitna"),
    ("टाइमर", "timer"),
    ("मिनट", "minute"),
    ("सेकंड", "second"),
    ("टैब", "tab"),
    ("नया", "new"),
    ("फाइल", "file"),
    ("फ़ाइल", "file"),
    ("क्लिपबोर्ड", "clipboard"),
    ("रिफ्रेश", "refresh"),
    ("कॉपी", "copy"),
    ("पेस्ट", "paste"),
    ("सेव", "save"),
)


def _clean(text: str) -> str:
    s = (text or "").strip()
    for hi, en in _DEVANAGARI_MAP:
        if hi in s:
            s = s.replace(hi, f" {en} ")
    return re.sub(r"\s+", " ", s).strip()


def parse_pc_command(text: str) -> Optional[PCAction]:
    """Parse a Hinglish or English PC control command into a safe PCAction, or None."""
    if pc_plus.blocked(text):
        return None
    raw = pc_plus.normalize(_clean(text))
    if not raw or len(raw) > 160:
        return None
    low = raw.lower().strip(" .!?")

    extra = pc_plus.extra(raw)
    if extra:
        return extra
    # Explicit slash commands
    if low.startswith("/"):
        parts = raw[1:].strip().split(None, 1)
        cmd = parts[0].lower() if parts else ""
        arg = parts[1].strip() if len(parts) > 1 else ""
        if cmd == "open" and arg:
            return _match_open_target(arg)
        if cmd in ("vol", "volume"):
            if arg.lower() in ("up", "+"):
                return PCAction("volume", "up", "Increase volume")
            if arg.lower() in ("down", "-"):
                return PCAction("volume", "down", "Decrease volume")
            if arg.lower() == "mute":
                return PCAction("volume", "mute", "Toggle mute")
        if cmd == "mute":
            return PCAction("volume", "mute", "Toggle mute")
        if cmd == "screenshot":
            return PCAction("screenshot", "", "Take screenshot")
        if cmd in ("status", "battery", "sysinfo"):
            return PCAction("status", "", "Check battery & system status")
        if cmd == "lock":
            return PCAction("lock", "", "Lock Windows screen", needs_confirm=True)
        return None

    # 0. Voice Type / Dictate text directly at cursor ("type hello bhai", "likho good morning", "hello type kar do")
    type_patterns = [
        r"^(?:type|likho|dictate)\s+(.+)$",
        r"^(.+?)\s+(?:type karo|type kar do|type kr do|likh do|likho)$",
    ]
    for pat in type_patterns:
        m = re.match(pat, low)
        if m:
            # Preserve original casing from raw text when possible
            typed = m.group(1).strip()
            if typed and len(typed) >= 1 and typed not in ("karo", "kar do", "voice"):
                return PCAction("type_text", typed, f"Type: {typed[:28]}")

    # 1. YouTube direct video play vs search (English & Hinglish)
    yt_play_patterns = [
        r"^(?:play|chalao|chala do)\s+(.+?)\s+(?:on|in|pe|par|mein|me)\s+(?:youtube|yt)$",
        r"^(?:youtube|yt)\s+(?:pe|par|mein|me)\s+(.+?)\s+(?:chalao|chala do|play|play karo|play kar do|play kr do|bajao)$",
        r"^(?:youtube|yt)\s+(?:play|video\s+play|play\s+video)\s+(.+)$",
        r"^(.+?)\s+(?:on|in)\s+(?:youtube|yt)\s+(?:play|chalao|chala do|play karo|play kar do)$",
    ]
    for pat in yt_play_patterns:
        m = re.match(pat, low)
        if m:
            query = re.sub(r"\s+(?:karo|kar do|kr do|please|bhai|yaar)$", "", m.group(1).strip())
            if query:
                return PCAction("play_youtube", query, f"Play on YouTube: {query}")

    yt_search_patterns = [
        r"^search\s+(.+?)\s+(?:on|in|pe|par|me|mein)\s+(?:youtube|yt)$",
        r"^(?:youtube|yt)\s+(?:pe|par|mein|me)\s+(.+?)\s+(?:search|search karo|search kar do|dhundo|dikhao)$",
        r"^(?:youtube|yt)\s+search\s+(.+)$",
    ]
    for pat in yt_search_patterns:
        m = re.match(pat, low)
        if m:
            query = m.group(1).strip()
            if query:
                return PCAction("search_youtube", query, f"Search YouTube: {query}")

    # 1b. Smart Music / Video Play (Spotify if installed, else direct YouTube auto-play)
    music_patterns = [
        r"^(?:play|chalao|chala do|bajao)\s+(.+?)(?:\s+(?:karo|kar do|kr do|please))?$",
        r"^(.+?)\s+(?:song|songs|gaana|music|video|track)\s+(?:play|play karo|play kar do|play kr do|chalao|chala do|bajao)(?:\s+(?:karo|kar do|kr do))?$",
        r"^(.+?)\s+(?:play|play karo|play kar do|play kr do|chalao|chala do|bajao)$",
    ]
    if low not in ("play", "play pause", "play/pause", "play karo", "music chalao"):
        for idx_m, pat in enumerate(music_patterns):
            m = re.match(pat, low)
            if m:
                q_raw = m.group(1).strip()
                # Avoid hijacking "pause", "next song", "previous song", "video" alone, or app opens
                if not q_raw or q_raw in ("music", "song", "video", "pause", "next", "previous", "it", "this"):
                    continue
                if idx_m == 1:
                    kind_word = "video" if "video" in low else "song"
                    query = f"{q_raw} {kind_word}".strip()
                else:
                    query = q_raw
                # If user explicitly asked for a video, go straight to YouTube video auto-play
                if "video" in low:
                    return PCAction("play_youtube", query, f"Play video on YouTube: {query}")
                return PCAction("play_music", query, f"Play: {query}")

    # 2. Google / web search
    web_patterns = [
        r"^(?:search|google)\s+(.+?)\s+(?:on\s+google)?$",
        r"^google\s+(?:pe|par|mein|me)\s+(.+?)\s+(?:search karo|dhundo|batao|kholo)$",
    ]
    for pat in web_patterns:
        m = re.match(pat, low)
        if m and (low.startswith("google ") or "on google" in low or "search karo" in low):
            query = m.group(1).strip()
            if query:
                return PCAction("search_web", query, f"Search Google: {query}")

    # 3. Volume controls
    if re.search(r"\b(unmute|mute)\b", low) or re.search(r"\b(awaaz|awaz|sound|volume)\s+(band|mute)\b", low):
        return PCAction("volume", "mute", "Toggle mute")
    if re.search(r"\b(volume|awaaz|awaz|sound)\s+(?:ko\s+)?(up|badhao|badha|tez|zyada|high|increase|louder)\b", low) or re.search(
        r"\b(increase|raise|turn up)\s+(?:the\s+)?volume\b", low
    ):
        return PCAction("volume", "up", "Increase volume")
    if re.search(r"\b(volume|awaaz|awaz|sound)\s+(?:ko\s+)?(down|kam|ghatao|low|decrease|slow|quieter)\b", low) or re.search(
        r"\b(decrease|lower|turn down)\s+(?:the\s+)?volume\b", low
    ):
        return PCAction("volume", "down", "Decrease volume")

    # 4. Media controls
    if re.fullmatch(r"(?:play|pause|play pause|play/pause|resume|gaana roko|music roko|music chalao|pause karo|play karo)", low):
        return PCAction("media", "play_pause", "Play / Pause media")
    if re.search(r"\b(next track|next song|agla gaana|next music)\b", low):
        return PCAction("media", "next", "Next track")
    if re.search(r"\b(previous track|previous song|pichla gaana|prev song)\b", low):
        return PCAction("media", "prev", "Previous track")

    # 5. Screenshot (English, Hinglish, "screen short", and normalized Devanagari)
    if re.search(r"\b(take a screenshot|take screenshot|screenshot|screen shot|screen short|capture screen|snap screen)\b", low):
        if not any(q in low for q in ("what is a screenshot", "how to take", "kaise lete", "kya hota")):
            return PCAction("screenshot", "", "Save screenshot")

    # 6. Battery / System status
    if re.search(r"\b(battery|cpu usage|ram usage|system status|pc status)\b", low) and any(
        w in low for w in ("kitni", "kitna", "check", "status", "batao", "show", "percentage", "usage", "level")
    ):
        return PCAction("status", "", "Check battery & system status")

    # 7. Window management & app switching (never targets DesktopPetAI itself)
    if re.search(r"\b(kya\s+kya\s+khula|open\s+windows|running\s+apps|list\s+windows)\b", low):
        return PCAction("list_windows", "", "List open windows")
    m_focus = re.match(r"^(?:switch\s+to|focus|go\s+to|bring)\s+(.+?)(?:\s+to\s+front|\s+window)?$", low)
    if not m_focus:
        m_focus = re.match(r"^(.+?)\s+(?:par\s+jao|pe\s+jao|samne\s+lao|ko\s+samne\s+lao)$", low)
    if m_focus:
        f_app = re.sub(r"\b(?:the|karo|kar do|please|bhai|yaar|ko|app)\b", "", m_focus.group(1)).strip()
        if f_app and f_app not in ("window", "tab", "next", "previous", "desktop"):
            return PCAction("focus_app", f_app, f"Switch to {f_app.title()}")
    m_min_app = re.match(r"^(?:minimize|minimise)\s+(.+)$", low)
    if m_min_app:
        t_app = re.sub(r"\b(?:the|karo|kar do|please|bhai|yaar|ko|app)\b", "", m_min_app.group(1)).strip()
        if t_app and t_app not in ("window", "this", "current", "active", "karo", "it"):
            return PCAction("window", f"minimize|{t_app}", f"Minimize {t_app.title()}")
    if re.search(r"\b(minimize|minimise)\s+(?:this\s+|current\s+|active\s+)?window\b", low) or low in ("window minimize karo", "minimize karo", "minimize", "chhota karo"):
        return PCAction("window", "minimize", "Minimize active window")
    if re.search(r"\b(maximize|maximise)\s+(?:this\s+|current\s+|active\s+)?window\b", low) or low in ("window maximize karo", "maximize karo", "maximize", "bada karo"):
        return PCAction("window", "maximize", "Maximize active window")
    if re.search(r"\bclose\s+(?:this\s+|current\s+|active\s+)?window\b", low) or low in ("window band karo", "close window"):
        return PCAction("window", "close", "Close active window", needs_confirm=True)

    # 7b. Brightness controls (up / down / exact percentage)
    m_br_num = re.search(r"\bbrightness\b.*?(\d{1,3})\s*%?", low) or re.search(r"(\d{1,3})\s*%?\s*\bbrightness\b", low)
    if m_br_num:
        val = max(5, min(100, int(m_br_num.group(1))))
        return PCAction("brightness", str(val), f"Set brightness to {val}%")
    if re.search(r"\bbrightness\b.*\b(up|badhao|badha|zyada|high|increase|full|max|tez)\b", low) or re.search(
        r"\b(increase|raise|full|max)\s+(?:the\s+)?brightness\b", low
    ):
        return PCAction("brightness", "up", "Increase brightness")
    if re.search(r"\bbrightness\b.*\b(down|kam|ghatao|low|decrease|dim|min)\b", low) or re.search(
        r"\b(decrease|lower|dim)\s+(?:the\s+)?brightness\b", low
    ):
        return PCAction("brightness", "down", "Decrease brightness")

    # 7c. Wi-Fi controls
    if re.search(r"\b(wi-?fi)\b", low):
        if re.search(r"\b(off|band|disable|disconnect|turn off|switch off)\b", low):
            return PCAction("wifi", "off", "Turn Wi-Fi off")
        if re.search(r"\b(on|chalu|enable|connect|turn on|switch on)\b", low):
            return PCAction("wifi", "on", "Turn Wi-Fi on")
        if re.search(r"\b(settings|open|kholo)\b", low):
            return PCAction("wifi", "settings", "Open Wi-Fi settings")

    # 7d. Bluetooth controls
    if re.search(r"\b(bluetooth|blitooth|blue tooth)\b", low):
        if re.search(r"\b(off|band|disable|disconnect|turn off|switch off)\b", low):
            return PCAction("bluetooth", "off", "Turn Bluetooth off")
        if re.search(r"\b(on|chalu|enable|connect|turn on|switch on)\b", low):
            return PCAction("bluetooth", "on", "Turn Bluetooth on")
        if re.search(r"\b(settings|open|kholo)\b", low):
            return PCAction("bluetooth", "settings", "Open Bluetooth settings")

    # 7e. Power controls (Shutdown / Restart / Sleep — ALWAYS requires confirmation!)
    if re.search(r"\b(cancel\s+shutdown|shutdown\s+cancel|abort\s+shutdown)\b", low):
        return PCAction("power", "cancel", "Cancel scheduled shutdown")
    if re.search(r"\b(shut\s*down|sutdown)\b", low) or re.search(r"\b(pc|laptop|computer|system)\s+band\s+karo\b", low):
        return PCAction("power", "shutdown", "Shut down PC", needs_confirm=True)
    if re.search(r"\b(restart|reboot)\s*(?:the\s+)?(?:pc|laptop|computer|system)?\b", low) and any(
        w in low for w in ("pc", "laptop", "computer", "system", "karo", "now")
    ) or low in ("restart", "reboot", "restart pc", "pc restart karo"):
        return PCAction("power", "restart", "Restart PC", needs_confirm=True)
    if re.search(r"\b(sleep\s+(?:the\s+)?(?:pc|laptop|computer|mode)|(?:pc|laptop|computer)\s+sleep)\b", low):
        return PCAction("power", "sleep", "Put PC to sleep", needs_confirm=True)

    # 8. Lock PC (requires confirmation)
    if re.search(r"\b(lock\s+(?:the\s+)?(?:pc|screen|computer|laptop)|(?:pc|screen|laptop)\s+lock\s+karo)\b", low):
        return PCAction("lock", "", "Lock Windows screen", needs_confirm=True)

    # 8b. Offline Time & Date
    if re.search(r"\b(what(?:'s| is)?\s+(?:the\s+)?time|current\s+time|time\s+kya\s+hua|kya\s+time\s+hai|kitna\s+baja|samay\s+kya)\b", low) or low in ("time", "time batao"):
        return PCAction("time_date", "time", "Tell current time")
    if re.search(r"\b(what(?:'s| is)?\s+(?:today'?s\s+)?date|aaj\s+ki\s+(?:date|tarikh)|aaj\s+ka\s+din|today'?s\s+date|date\s+batao)\b", low) or low in ("date", "aaj ki date"):
        return PCAction("time_date", "date", "Tell today's date")

    # 8c. Offline Quick Math (e.g. "25 plus 37", "120 * 4", "500 minus 125")
    math_expr = _extract_quick_math(low)
    if math_expr is not None:
        return PCAction("quick_math", math_expr, f"Calculate {math_expr}")

    # 8d. Offline Quick Timer ("5 minute ka timer laga do", "set timer for 30 seconds")
    m_timer = re.search(
        r"(?:set\s+(?:a\s+)?)?timer(?:\s+(?:for|of))?\s+(\d+)\s*(s|sec|secs|second|seconds|m|min|mins|minute|minutes|h|hr|hrs|hour|hours)\b"
        r"|^(\d+)\s*(s|sec|secs|second|seconds|m|min|mins|minute|minutes|h|hr|hrs|hour|hours)\s+(?:ka\s+)?timer\b",
        low,
    )
    if m_timer:
        num = int(m_timer.group(1) or m_timer.group(3))
        unit = (m_timer.group(2) or m_timer.group(4)).lower()
        mult = 3600 if unit.startswith("h") else (60 if unit.startswith("m") else 1)
        secs = max(1, min(86400, num * mult))
        unit_lbl = "hr" if mult == 3600 else ("min" if mult == 60 else "sec")
        return PCAction("timer", str(secs), f"Set timer for {num} {unit_lbl}")

    # 8e. Safe Browser / Desktop Hotkeys (offline, 0 API)
    hotkey_rules = [
        (r"\b(?:new\s+tab|naya\s+tab)\b", "new_tab", "Open new tab"),
        (r"\b(?:close\s+tab|tab\s+band)\b", "close_tab", "Close current tab"),
        (r"\b(?:reopen\s+tab|wapas\s+tab|restore\s+tab)\b", "reopen_tab", "Reopen closed tab"),
        (r"\b(?:next\s+tab|agla\s+tab)\b", "next_tab", "Switch to next tab"),
        (r"\b(?:prev(?:ious)?\s+tab|pichla\s+tab)\b", "prev_tab", "Switch to previous tab"),
        (r"\b(?:switch\s+window|next\s+window|window\s+badlo|alt\s+tab)\b", "switch_window", "Switch window"),
        (r"\b(?:show\s+desktop|desktop\s+dikhao|sab\s+minimize)\b", "show_desktop", "Show desktop"),
        (r"\b(?:refresh\s+(?:page|tab|screen)?|reload\s+page|page\s+refresh)\b", "refresh", "Refresh page"),
        (r"\b(?:task\s+view|all\s+windows)\b", "task_view", "Open Task View"),
    ]
    for pat, hk, lbl in hotkey_rules:
        if re.search(pat, low):
            return PCAction("hotkey", hk, lbl)
    if low in ("copy", "copy karo", "copy kar do"):
        return PCAction("hotkey", "copy", "Copy (Ctrl+C)")
    if low in ("paste", "paste karo", "paste kar do"):
        return PCAction("hotkey", "paste", "Paste (Ctrl+V)")
    if low in ("save", "save karo", "save kar do", "file save karo"):
        return PCAction("hotkey", "save", "Save (Ctrl+S)")

    # 8f. Clipboard quick actions
    if re.search(r"\b(?:clear\s+clipboard|clipboard\s+(?:clear|saaf|khali))\b", low):
        return PCAction("clipboard", "clear", "Clear clipboard")
    if re.search(r"\b(?:read\s+clipboard|what(?:'s| is)\s+in\s+(?:my\s+)?clipboard|clipboard\s+(?:me|mein)\s+kya)\b", low):
        return PCAction("clipboard", "read", "Read clipboard")

    # 8g. Find & open local file ("find file resume", "downloads mein resume dhoondo", "open file budget")
    file_pats = [
        r"^(?:find|search|open|locate)\s+file\s+(.+)$",
        r"^(?:downloads?|desktop|documents?)\s+(?:me|mein|pe)\s+(.+?)\s+(?:file\s+)?(?:dhoondo|dhundo|find|search|kholo|open)$",
        r"^(.+?)\s+file\s+(?:dhoondo|dhundo|kholo|open karo|find karo)$",
    ]
    for pat in file_pats:
        m = re.match(pat, low)
        if m:
            q = re.sub(r"\s+(?:karo|kar do|please|file)$", "", m.group(1).strip())
            if q and len(q) >= 2:
                return PCAction("find_file", q, f"Find file: {q}")

    # 8h. Close specific named app (confirmation-gated)
    close_app_pats = [
        r"^(?:close|kill|exit|quit|band karo)\s+([a-z0-9 ._-]{2,30})$",
        r"^([a-z0-9 ._-]{2,30})\s+(?:band karo|band kar do|close karo|close kar do|exit karo)$",
    ]
    for pat in close_app_pats:
        m = re.match(pat, low)
        if m:
            app_q = m.group(1).strip()
            if app_q not in ("window", "this window", "active window", "current window", "tab", "wifi", "wi-fi", "bluetooth", "pc", "laptop", "computer", "typing", "dictation"):
                if app_q in APP_ALIASES or _find_installed_app(app_q) is not None:
                    return PCAction("close_app", app_q, f"Close {app_q.title()}", needs_confirm=True)

    # 9. Open whitelisted app or website
    open_patterns = [
        r"^(?:please\s+)?(?:open|launch|start|kholo|khol do)\s+(.+)$",
        r"^(.+?)\s+(?:kholo|khol do|open|open karo|chalu karo|start karo|launch karo)(?:\s+(?:bhai|yaar|please|karo|do))?$",
    ]
    for pat in open_patterns:
        m = re.match(pat, low)
        if m:
            target = m.group(1).strip()
            action = _match_open_target(target)
            if action is not None:
                return action

    # Layer 3: Check self-learned offline cache (0 API)
    learned = lookup_learned_command(raw)
    if learned:
        return learned[0]

    return None


def _match_open_target(target: str) -> Optional[PCAction]:
    key = target.lower().strip(" .!?")
    key = re.sub(r"^(?:the|my|app)\s+", "", key)
    if key in FOLDER_ALIASES:
        label, folder_name = FOLDER_ALIASES[key]
        return PCAction("open_folder", folder_name, f"Open {label} folder")
    if key in APP_ALIASES:
        label, cmd = APP_ALIASES[key]
        return PCAction("open_app", cmd, f"Open {label}")
    if key in SITE_ALIASES:
        label, url = SITE_ALIASES[key]
        return PCAction("open_url", url, f"Open {label}")
    if re.fullmatch(r"(?:https?://)?[a-z0-9.-]+\.[a-z]{2,}(?:/[^\s]*)?", key):
        url = key if key.startswith(("http://", "https://")) else f"https://{key}"
        return PCAction("open_url", url, f"Open {key}")
    # Auto-discovered Windows Start Menu apps (fuzzy offline match, 0 API)
    installed = _find_installed_app(key)
    if installed is not None:
        disp_name, lnk_path = installed
        return PCAction("open_app", lnk_path, f"Open {disp_name}")
    return None


def _extract_quick_math(low: str) -> Optional[str]:
    cleaned = re.sub(r"^(?:calculate|calc|what is|what's|kitna hota hai|batao)\s+", "", low).strip()
    cleaned = re.sub(r"\s+(?:kitna hota hai|kitna hoga|batao)$", "", cleaned).strip()
    repls = [
        (r"\b(?:plus|add|jodo)\b", "+"),
        (r"\b(?:minus|subtract|ghatao)\b", "-"),
        (r"\b(?:times|multiplied by|multiply by|into|guna|x)\b", "*"),
        (r"\b(?:divided by|divide by|by|bhag)\b", "/"),
    ]
    for pat, sym in repls:
        cleaned = re.sub(pat, f" {sym} ", cleaned)
    cleaned = re.sub(r"\s+", " ", cleaned).strip()
    if not re.fullmatch(r"\d+(?:\.\d+)?\s*[+\-*/]\s*\d+(?:\.\d+)?", cleaned):
        return None
    return cleaned


def _eval_quick_math(expr: str) -> Tuple[bool, str]:
    m = re.fullmatch(r"(\d+(?:\.\d+)?)\s*([+\-*/])\s*(\d+(?:\.\d+)?)", expr.strip())
    if not m:
        return False, "Could not parse calculation."
    a, op, b = float(m.group(1)), m.group(2), float(m.group(3))
    if op == "+":
        res = a + b
    elif op == "-":
        res = a - b
    elif op == "*":
        res = a * b
    elif op == "/":
        if b == 0:
            return False, "Cannot divide by zero."
        res = a / b
    else:
        return False, "Unsupported operator."
    val = str(int(res)) if res.is_integer() else f"{res:.4f}".rstrip("0").rstrip(".")
    return True, f"{expr} = {val}"


def _find_chrome_exe() -> Optional[str]:
    """Locate Google Chrome executable on Windows if installed."""
    import shutil
    found = shutil.which("chrome") or shutil.which("chrome.exe")
    if found:
        return found
    if sys.platform == "win32":
        candidates = [
            Path(os.environ.get("PROGRAMFILES", r"C:\Program Files")) / "Google" / "Chrome" / "Application" / "chrome.exe",
            Path(os.environ.get("PROGRAMFILES(X86)", r"C:\Program Files (x86)")) / "Google" / "Chrome" / "Application" / "chrome.exe",
            Path(os.environ.get("LOCALAPPDATA", "")) / "Google" / "Chrome" / "Application" / "chrome.exe",
        ]
        for c in candidates:
            if c.exists():
                return str(c)
    return None


def _try_launch_installed_webapp(app_name: str) -> bool:
    """Launch an installed Windows PWA/Store app (e.g. YouTube) via Start Menu shortcut or AppsFolder."""
    if sys.platform != "win32":
        return False
    target_low = app_name.lower()
    search_roots = [
        Path(os.environ.get("APPDATA", "")) / "Microsoft" / "Windows" / "Start Menu" / "Programs",
        Path(os.environ.get("PROGRAMDATA", r"C:\ProgramData")) / "Microsoft" / "Windows" / "Start Menu" / "Programs",
        Path.home() / "Desktop",
    ]
    for root in search_roots:
        if not root.exists():
            continue
        try:
            for lnk in root.rglob("*.lnk"):
                if lnk.stem.lower() == target_low or target_low in lnk.stem.lower():
                    os.startfile(str(lnk))
                    return True
        except Exception:
            continue

    # Fallback: check Windows Start Apps (Microsoft Store / Edge/Chrome PWA AppID)
    try:
        safe = app_name.replace("'", "''")
        ps = (
            f"$a = Get-StartApps | Where-Object {{ $_.Name -ieq '{safe}' }} | Select-Object -First 1; "
            "if ($a) { Start-Process ('shell:AppsFolder\' + $a.AppID); exit 0 } else { exit 1 }"
        )
        res = subprocess.run(
            ["powershell", "-NoProfile", "-WindowStyle", "Hidden", "-Command", ps],
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            timeout=4,
        )
        return res.returncode == 0
    except Exception:
        return False


def _is_spotify_installed() -> Optional[str]:
    """Return Spotify exe/URI if Spotify desktop app is installed on Windows, else None."""
    if sys.platform != "win32":
        return None
    import shutil
    found = shutil.which("spotify") or shutil.which("Spotify.exe")
    if found:
        return found
    for c in (
        Path(os.environ.get("APPDATA", "")) / "Spotify" / "Spotify.exe",
        Path(os.environ.get("LOCALAPPDATA", "")) / "Microsoft" / "WindowsApps" / "Spotify.exe",
    ):
        if c.exists():
            return str(c)
    try:
        ps = "$a = Get-StartApps | Where-Object { $_.Name -like '*Spotify*' } | Select-Object -First 1; if ($a) { exit 0 } else { exit 1 }"
        res = subprocess.run(
            ["powershell", "-NoProfile", "-WindowStyle", "Hidden", "-Command", ps],
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            timeout=3,
        )
        if res.returncode == 0:
            return "spotify:"
    except Exception:
        pass
    return None


def _resolve_youtube_first_video_url(query: str) -> str:
    """Resolve the top YouTube video watch URL for direct auto-play (falls back to search URL)."""
    q = urllib.parse.quote_plus(query)
    search_url = f"https://www.youtube.com/results?search_query={q}"
    try:
        req = urllib.request.Request(
            search_url,
            headers={
                "User-Agent": (
                    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
                    "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/126.0.0.0 Safari/537.36"
                ),
                "Accept-Language": "en-US,en;q=0.9",
                "Cookie": "CONSENT=YES+cb; SOCS=CAI",
            },
        )
        with urllib.request.urlopen(req, timeout=6.0) as resp:
            html = resp.read(1800000).decode("utf-8", errors="ignore")
        m = re.search(r'"videoRenderer":\{"videoId":"([A-Za-z0-9_-]{11})"', html)
        if not m:
            m = re.search(r'"videoId":"([A-Za-z0-9_-]{11})"', html)
        if m:
            return f"https://www.youtube.com/watch?v={m.group(1)}&autoplay=1"
    except Exception:
        pass
    return search_url


def _try_search_open_youtube_app(query: str) -> bool:
    """If a standalone YouTube app/PWA window is already open on Windows, focus its search bar (/) and search."""
    if sys.platform != "win32":
        return False
    try:
        import win32gui
        target_hwnd = 0

        def _enum_cb(hwnd, _):
            nonlocal target_hwnd
            if target_hwnd or not win32gui.IsWindowVisible(hwnd):
                return
            title = (win32gui.GetWindowText(hwnd) or "").strip()
            low = title.lower()
            if "youtube" in low and "google chrome" not in low and "microsoft edge" not in low:
                target_hwnd = hwnd

        win32gui.EnumWindows(_enum_cb, None)
        if not target_hwnd:
            return False
        win32gui.ShowWindow(target_hwnd, 9)  # SW_RESTORE
        win32gui.SetForegroundWindow(target_hwnd)
        time.sleep(0.25)
        # Press '/' (VK_OEM_2 = 0xBF) to jump directly into YouTube's search bar
        _tap_vk(0xBF)
        time.sleep(0.15)
        user32 = ctypes.windll.user32
        user32.keybd_event(0x11, 0, 0, 0)
        user32.keybd_event(ord("A"), 0, 0, 0)
        user32.keybd_event(ord("A"), 0, 0x0002, 0)
        user32.keybd_event(0x11, 0, 0x0002, 0)
        time.sleep(0.08)
        from src.voice_typing import paste_text_at_cursor
        if not paste_text_at_cursor(query):
            return False
        time.sleep(0.12)
        _tap_vk(0x0D)  # VK_RETURN
        return True
    except Exception:
        return False


def _set_windows_brightness(mode: str) -> Tuple[bool, str]:
    if sys.platform != "win32":
        return False, "Brightness control is supported on Windows."
    if mode.isdigit():
        val = max(5, min(100, int(mode)))
        ps = (
            f"$m = Get-WmiObject -Namespace root/WMI -Class WmiMonitorBrightnessMethods -ErrorAction Stop; "
            f"$m.WmiSetBrightness(1, {val}); $expected = {val}"
        )
    else:
        delta = 20 if mode == "up" else -20
        ps = (
            "$cur = (Get-WmiObject -Namespace root/WMI -Class WmiMonitorBrightness -ErrorAction Stop).CurrentBrightness; "
            f"$nxt = [Math]::Max(5, [Math]::Min(100, [int]$cur + ({delta}))); "
            "$m = Get-WmiObject -Namespace root/WMI -Class WmiMonitorBrightnessMethods -ErrorAction Stop; "
            "$m.WmiSetBrightness(1, $nxt); $expected = $nxt"
        )
    ps = "$ErrorActionPreference='Stop'; " + ps + (
        "; Start-Sleep -Milliseconds 200; "
        "$actual=(Get-WmiObject -Namespace root/WMI -Class WmiMonitorBrightness).CurrentBrightness; "
        "if ($null -eq $actual -or $actual -ne $expected) {exit 3}; Write-Output $actual")
    try:
        res = subprocess.run(
            ["powershell", "-NoProfile", "-WindowStyle", "Hidden", "-Command", ps],
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
            capture_output=True,
            text=True,
            timeout=5,
        )
        if res.returncode == 0:
            lvl = (res.stdout or "").strip().splitlines()[-1] if (res.stdout or "").strip() else mode
            return True, f"Brightness set to {lvl}%"
        return False, "Brightness control unavailable on this display (external monitors may not support WMI)."
    except Exception as exc:
        return False, f"Brightness failed: {exc}"


def _toggle_windows_radio(kind: str, state: str) -> Tuple[bool, str]:
    """Toggle Windows Wi-Fi or Bluetooth via WinRT Radio API (no admin required), fallback to Settings."""
    label = "Wi-Fi" if kind == "wifi" else "Bluetooth"
    settings_uri = "ms-settings:network-wifi" if kind == "wifi" else "ms-settings:bluetooth"
    if sys.platform != "win32":
        return False, f"{label} control is supported on Windows."
    if state == "settings":
        os.startfile(settings_uri)
        return True, f"Opened {label} settings"

    target_kind = "WiFi" if kind == "wifi" else "Bluetooth"
    target_state = "On" if state == "on" else "Off"
    ps = (
        "Add-Type -AssemblyName System.Runtime.WindowsRuntime; "
        "$asTask = ([System.WindowsRuntimeSystemExtensions].GetMethods() | Where-Object { "
        "$_.Name -eq 'AsTask' -and $_.GetParameters().Count -eq 1 -and $_.GetParameters()[0].ParameterType.Name -eq 'IAsyncOperation`1' })[0]; "
        "Function Await($Op, $Type) { $t = $asTask.MakeGenericMethod($Type).Invoke($null, @($Op)); $t.Wait(); $t.Result }; "
        "[Windows.Devices.Radios.Radio,Windows.System.Devices,ContentType=WindowsRuntime] | Out-Null; "
        "[Windows.Devices.Radios.RadioAccessStatus,Windows.System.Devices,ContentType=WindowsRuntime] | Out-Null; "
        "[Windows.Devices.Radios.RadioState,Windows.System.Devices,ContentType=WindowsRuntime] | Out-Null; "
        "Await ([Windows.Devices.Radios.Radio]::RequestAccessAsync()) ([Windows.Devices.Radios.RadioAccessStatus]) | Out-Null; "
        "$radios = Await ([Windows.Devices.Radios.Radio]::GetRadiosAsync()) ([System.Collections.Generic.IReadOnlyList[Windows.Devices.Radios.Radio]]); "
        f"$r = $radios | Where-Object {{ $_.Kind -eq '{target_kind}' }} | Select-Object -First 1; "
        f"if (-not $r) {{ exit 2 }}; "
        f"Await ($r.SetStateAsync('{target_state}')) ([Windows.Devices.Radios.RadioAccessStatus]) | Out-Null; Start-Sleep -Milliseconds 300; if ($r.State -ne '{target_state}') {{ exit 3 }}; exit 0"
    )
    try:
        res = subprocess.run(
            ["powershell", "-NoProfile", "-WindowStyle", "Hidden", "-Command", ps],
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            timeout=6,
        )
        if res.returncode == 0:
            return True, f"{label} turned {state}"
    except Exception:
        pass
    os.startfile(settings_uri)
    return False, f"Could not verify {label} {state}. Settings opened."


def _open_url_smart(url: str) -> str:
    """Open URL in Google Chrome if installed; otherwise fall back to the system default browser."""
    chrome = _find_chrome_exe()
    if chrome and sys.platform == "win32":
        try:
            subprocess.Popen(
                [chrome, url],
                creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
            )
            return "Chrome"
        except Exception:
            pass
    if not webbrowser.open(url):
        raise OSError("Browser rejected URL")
    return "Browser"


def _tap_vk(vk_code: int, times: int = 1) -> None:
    if sys.platform != "win32":
        return
    user32 = ctypes.windll.user32
    KEYEVENTF_KEYUP = 0x0002
    for _ in range(max(1, times)):
        user32.keybd_event(vk_code, 0, 0, 0)
        user32.keybd_event(vk_code, 0, KEYEVENTF_KEYUP, 0)


def _win_known_folder(guid_str: str) -> Optional[Path]:
    """Resolve the real Windows Shell folder (handles OneDrive-redirected Pictures/Screenshots)."""
    if sys.platform != "win32":
        return None
    try:
        import uuid

        class _GUID(ctypes.Structure):
            _fields_ = [
                ("Data1", ctypes.c_uint32),
                ("Data2", ctypes.c_uint16),
                ("Data3", ctypes.c_uint16),
                ("Data4", ctypes.c_ubyte * 8),
            ]

        u = uuid.UUID(guid_str)
        guid = _GUID(u.time_low, u.time_mid, u.time_hi_version, (ctypes.c_ubyte * 8)(*u.bytes[8:]))
        path_ptr = ctypes.c_wchar_p()
        res = ctypes.windll.shell32.SHGetKnownFolderPath(ctypes.byref(guid), 0, None, ctypes.byref(path_ptr))
        if res == 0 and path_ptr.value:
            p = Path(path_ptr.value)
            ctypes.windll.ole32.CoTaskMemFree(path_ptr)
            return p
    except Exception:
        return None
    return None


def _resolve_screenshots_dir() -> Path:
    """Return the user's real Pictures/Screenshots folder (preferring OneDrive Personal Pictures/Screenshots when present)."""
    # 1. Prefer OneDrive Personal/Consumer Pictures/Screenshots (shown as '<Name> - Personal > Pictures > Screenshots' in Explorer)
    for env_key in ("OneDriveConsumer", "OneDrive", "OneDriveCommercial"):
        od = (os.environ.get(env_key) or "").strip()
        if od:
            od_pic = Path(od) / "Pictures"
            if od_pic.is_dir():
                return od_pic / "Screenshots"
    if (Path.home() / "OneDrive" / "Pictures").is_dir():
        return Path.home() / "OneDrive" / "Pictures" / "Screenshots"

    # 2. Windows Known Folders: FOLDERID_Screenshots, then FOLDERID_Pictures
    ss_dir = _win_known_folder("{B7BEDE81-DF94-4682-A7D8-57A52620B86F}")
    if ss_dir is not None:
        return ss_dir
    pic_dir = _win_known_folder("{33E28130-4E1E-4676-835A-98395C3BC3BB}")
    if pic_dir is not None:
        return pic_dir / "Screenshots"

    # 3. Standard local fallbacks
    for candidate in (
        Path.home() / "Pictures" / "Screenshots",
        Path.home() / "Pictures",
        Path.home() / "Desktop",
    ):
        if candidate.parent.exists():
            return candidate
    return Path.home() / "Pictures"


def _take_screenshot() -> Tuple[bool, str]:
    from src import privacy
    from src.config import load_settings

    settings = load_settings()
    if settings.privacy_locked or settings.screen_mode == "Privacy Mode":
        return False, "Screen capture is disabled in Privacy settings."

    try:
        scope = privacy.scope(settings.screen_mode)
        if scope in ("ask", "area"):
            return False, "Use Attach screen to choose the capture area."
        image = privacy.capture(scope, None, settings.blocked_apps)
    except privacy.Denied as exc:
        return False, str(exc)

    out_dir = _resolve_screenshots_dir()
    out_dir.mkdir(parents=True, exist_ok=True)
    fname = f"PetScreenshot_{dt.datetime.now().strftime('%Y%m%d_%H%M%S_%f')}.png"
    dest = out_dir / fname
    image.save(dest, "PNG")
    if not dest.exists():
        return False, "Screenshot file could not be written."
    return True, f"Screenshot saved: {dest}"


def _system_status() -> Tuple[bool, str]:
    import psutil

    cpu = psutil.cpu_percent(interval=0.1)
    ram = psutil.virtual_memory().percent
    parts = [f"CPU {cpu:.0f}%", f"RAM {ram:.0f}%"]
    batt = getattr(psutil, "sensors_battery", lambda: None)()
    if batt is not None:
        plug = "charging" if batt.power_plugged else "on battery"
        parts.insert(0, f"Battery {batt.percent:.0f}% ({plug})")
    return True, " • ".join(parts)


def execute_pc_action(action: PCAction) -> Tuple[bool, str]:
    """Execute a validated whitelisted PCAction and return (ok, human_message)."""
    try:
        if action.kind == "type_text":
            from src.voice_typing import paste_text_at_cursor
            ok = paste_text_at_cursor(action.target)
            return (True, f"Typed: {action.target[:40]}") if ok else (False, "Could not type at cursor.")

        if action.kind == "open_url":
            site_name = action.label.replace("Open ", "").strip()
            if site_name.lower() == "youtube" and _try_launch_installed_webapp("YouTube"):
                return True, "Opened YouTube app"
            opened_in = _open_url_smart(action.target)
            return True, f"Sent {site_name} to {opened_in}"

        if action.kind == "play_youtube":
            video_url = _resolve_youtube_first_video_url(action.target)
            opened_in = _open_url_smart(video_url)
            return True, f"Playing on YouTube ({opened_in}): {action.target}"

        if action.kind == "play_music":
            if _is_spotify_installed():
                q = urllib.parse.quote(action.target)
                os.startfile(f"spotify:search:{q}")
                return True, f"Playing in Spotify: {action.target}"
            video_url = _resolve_youtube_first_video_url(action.target)
            opened_in = _open_url_smart(video_url)
            return True, f"Spotify not found — playing on YouTube ({opened_in}): {action.target}"

        if action.kind == "search_youtube":
            if _try_search_open_youtube_app(action.target):
                return True, f"Searched in YouTube app: {action.target}"
            q = urllib.parse.quote_plus(action.target)
            opened_in = _open_url_smart(f"https://www.youtube.com/results?search_query={q}")
            return True, f"YouTube search opened in {opened_in}: {action.target}"

        if action.kind == "search_web":
            q = urllib.parse.quote_plus(action.target)
            opened_in = _open_url_smart(f"https://www.google.com/search?q={q}")
            return True, f"Google search opened in {opened_in}: {action.target}"

        if action.kind == "open_app":
            if sys.platform != "win32":
                return False, "App launch is supported on Windows."
            import shutil
            cmd = action.target
            if cmd.endswith(":"):
                os.startfile(cmd)
            else:
                resolved = shutil.which(cmd) or cmd
                if cmd=="code":
                    for root in (Path(os.getenv("LOCALAPPDATA",""))/"Programs",Path(os.getenv("ProgramFiles",""))):
                        exe=root/"Microsoft VS Code"/"Code.exe"
                        if exe.is_file():
                            resolved=str(exe)
                            break
                os.startfile(resolved)
            hint = {"code":"Code.exe","chrome":"chrome.exe","notepad.exe":"notepad.exe",
                    "msedge":"msedge.exe","calc.exe":"CalculatorApp.exe","mspaint.exe":"mspaint.exe"}.get(cmd)
            if hint:
                for _ in range(15):
                    if any(p.lower()==hint.lower() for _,_,p,_ in _list_user_windows()):
                        return True, f"Window detected: {hint}"
                    time.sleep(.12)
                return False, f"Launch requested but window not verified: {hint}"
            return True, f"Launch requested: {action.label}"

        if action.kind == "volume":
            return pc_plus.audio(action.target)
        if action.kind == "manage_file":
            return pc_plus.manage(action.target)
        if action.kind == "mouse":
            return pc_plus.pointer(action.target)

        if action.kind == "media":
            vk = {
                "play_pause": VK_MEDIA_PLAY_PAUSE,
                "next": VK_MEDIA_NEXT_TRACK,
                "prev": VK_MEDIA_PREV_TRACK,
            }.get(action.target)
            if vk is not None:
                _tap_vk(vk, times=1)
                return True, action.label

        if action.kind == "window":
            return _control_user_window(action.target)

        if action.kind == "focus_app":
            return _focus_named_app(action.target)

        if action.kind == "list_windows":
            return _list_open_windows_summary()

        if action.kind == "brightness":
            return _set_windows_brightness(action.target)

        if action.kind in ("wifi", "bluetooth"):
            return _toggle_windows_radio(action.kind, action.target)

        if action.kind == "power":
            if sys.platform != "win32":
                return False, "Power controls are supported on Windows."
            cf = getattr(subprocess, "CREATE_NO_WINDOW", 0)
            if action.target == "shutdown":
                subprocess.Popen(["shutdown", "/s", "/t", "5"], creationflags=cf)
                return True, "Shutting down PC in 5 seconds..."
            if action.target == "restart":
                subprocess.Popen(["shutdown", "/r", "/t", "5"], creationflags=cf)
                return True, "Restarting PC in 5 seconds..."
            if action.target == "cancel":
                subprocess.Popen(["shutdown", "/a"], creationflags=cf)
                return True, "Scheduled shutdown cancelled"
            if action.target == "sleep":
                subprocess.Popen(["rundll32.exe", "powrprof.dll,SetSuspendState", "0,1,0"], creationflags=cf)
                return True, "Putting PC to sleep..."

        if action.kind == "lock":
            if sys.platform != "win32":
                return False, "Screen lock is supported on Windows."
            ctypes.windll.user32.LockWorkStation()
            return True, "Screen locked"

        if action.kind == "screenshot":
            return _take_screenshot()

        if action.kind == "status":
            return _system_status()

        if action.kind == "time_date":
            now = dt.datetime.now()
            if action.target == "date":
                return True, f"Aaj ki date {now.strftime('%A, %d %B %Y')} hai."
            return True, f"Abhi time {now.strftime('%I:%M %p').lstrip('0')} ho raha hai."

        if action.kind == "quick_math":
            return _eval_quick_math(action.target)

        if action.kind == "open_folder":
            folder = Path.home() / action.target
            if not folder.exists():
                return False, f"Folder not found: {action.target}"
            if sys.platform == "win32":
                os.startfile(str(folder))
            return True, f"Opened {action.target} folder"

        if action.kind == "hotkey":
            return _execute_hotkey(action.target)

        if action.kind == "close_app":
            return _close_named_app(action.target)

        if action.kind == "find_file":
            return _find_and_open_file(action.target)

        if action.kind == "timer":
            return _start_quick_timer(action.target)

        if action.kind == "clipboard":
            return _handle_clipboard(action.target)

        return False, "Unsupported PC action."
    except Exception as exc:
        return False, f"PC action failed: {exc}"


# ---------------------------------------------------------------------------
# Layer 1 Upgrades: Auto App Scanner, Safe Hotkeys, File Finder, Timer, Multi-Command
# ---------------------------------------------------------------------------

_INSTALLED_APPS_CACHE: Optional[Dict[str, Tuple[str, str]]] = None
_TIMER_CALLBACK: Optional[Callable[[str], None]] = None

HOTKEY_SPECS: Dict[str, Tuple[List[int], str]] = {
    "new_tab": ([0x11, 0x54], "Opened new tab"),                    # Ctrl+T
    "close_tab": ([0x11, 0x57], "Closed tab"),                      # Ctrl+W
    "reopen_tab": ([0x11, 0x10, 0x54], "Reopened closed tab"),      # Ctrl+Shift+T
    "next_tab": ([0x11, 0x09], "Switched to next tab"),             # Ctrl+Tab
    "prev_tab": ([0x11, 0x10, 0x09], "Switched to previous tab"),   # Ctrl+Shift+Tab
    "switch_window": ([0x12, 0x09], "Switched window"),             # Alt+Tab
    "show_desktop": ([0x5B, 0x44], "Toggled desktop"),              # Win+D
    "task_view": ([0x5B, 0x09], "Opened Task View"),                # Win+Tab
    "refresh": ([0x11, 0x52], "Refreshed page"),                    # Ctrl+R
    "copy": ([0x11, 0x43], "Copied (Ctrl+C)"),                      # Ctrl+C
    "paste": ([0x11, 0x56], "Pasted (Ctrl+V)"),                     # Ctrl+V
    "save": ([0x11, 0x53], "Saved (Ctrl+S)"),                       # Ctrl+S
    "undo": ([0x11, 0x5A], "Undid last action"),                    # Ctrl+Z
    "select_all": ([0x11, 0x41], "Selected all"),                   # Ctrl+A
}

ALLOWED_ACTION_KINDS = frozenset({
    "open_app", "close_app", "open_url", "open_folder",
    "play_youtube", "play_music", "search_youtube", "search_web",
    "volume", "media", "brightness", "wifi", "bluetooth",
    "window", "focus_app", "list_windows", "hotkey", "timer", "find_file", "clipboard",
    "screenshot", "status", "time_date", "quick_math",
    "type_text", "lock", "power",
})


def register_timer_callback(cb: Optional[Callable[[str], None]]) -> None:
    """Register a UI callback invoked when a quick timer finishes."""
    global _TIMER_CALLBACK
    _TIMER_CALLBACK = cb


def scan_installed_apps(force_refresh: bool = False) -> Dict[str, Tuple[str, str]]:
    """Scan Windows Start Menu shortcuts (.lnk) once and cache lowercase_name -> (Display, Path)."""
    global _INSTALLED_APPS_CACHE
    if _INSTALLED_APPS_CACHE is not None and not force_refresh:
        return _INSTALLED_APPS_CACHE
    found: Dict[str, Tuple[str, str]] = {}
    if sys.platform == "win32":
        roots = [
            Path(os.environ.get("APPDATA", "")) / "Microsoft" / "Windows" / "Start Menu" / "Programs",
            Path(os.environ.get("PROGRAMDATA", r"C:\ProgramData")) / "Microsoft" / "Windows" / "Start Menu" / "Programs",
        ]
        skip_words = ("uninstall", "readme", "help", "documentation", "manual", "license")
        for root in roots:
            if not root.exists():
                continue
            try:
                for lnk in root.rglob("*.lnk"):
                    stem = lnk.stem.strip()
                    low = stem.lower()
                    if not low or any(sw in low for sw in skip_words):
                        continue
                    found.setdefault(low, (stem, str(lnk)))
            except Exception:
                continue
    _INSTALLED_APPS_CACHE = found
    return found


def _find_installed_app(query: str, apps_override: Optional[Dict[str, Tuple[str, str]]] = None) -> Optional[Tuple[str, str]]:
    """Fuzzy-match a spoken app name against discovered Windows Start Menu apps."""
    q = (query or "").lower().strip()
    if not q or len(q) < 2:
        return None
    apps = apps_override if apps_override is not None else scan_installed_apps()
    if not apps:
        return None
    if q in apps:
        return apps[q]
    # Prefix / whole-word substring match
    for k, v in apps.items():
        if k.startswith(q + " ") or re.search(rf"\b{re.escape(q)}\b", k):
            return v
    matches = difflib.get_close_matches(q, list(apps.keys()), n=1, cutoff=0.76)
    if matches:
        return apps[matches[0]]
    return None


def _execute_hotkey(name: str) -> Tuple[bool, str]:
    spec = HOTKEY_SPECS.get((name or "").lower().strip())
    if spec is None:
        return False, f"Unknown hotkey: {name}"
    vks, label = spec
    if sys.platform != "win32":
        return False, "Hotkeys are supported on Windows."
    try:
        user32 = ctypes.windll.user32
        for vk in vks:
            user32.keybd_event(vk, 0, 0, 0)
        for vk in reversed(vks):
            user32.keybd_event(vk, 0, 0x0002, 0)
        return True, label
    except Exception as exc:
        return False, f"Hotkey failed: {exc}"


_PROTECTED_PROCESSES = frozenset({
    "explorer.exe", "csrss.exe", "wininit.exe", "services.exe", "lsass.exe",
    "svchost.exe", "dwm.exe", "system", "registry", "smss.exe", "winlogon.exe",
    "desktoppetai.exe",
})

_SKIP_WINDOW_CLASSES = frozenset({
    "Progman", "WorkerW", "Shell_TrayWnd", "Shell_SecondaryTrayWnd",
    "Windows.UI.Core.CoreWindow", "ApplicationManager_ImmersiveShellWindow",
})

_CLOSE_EXE_ALIASES = {
    "chrome": ("chrome.exe",),
    "google chrome": ("chrome.exe",),
    "browser": ("chrome.exe", "msedge.exe", "firefox.exe", "brave.exe"),
    "edge": ("msedge.exe",),
    "microsoft edge": ("msedge.exe",),
    "firefox": ("firefox.exe",),
    "brave": ("brave.exe",),
    "notepad": ("notepad.exe",),
    "calculator": ("calculatorapp.exe", "calc.exe"),
    "calc": ("calculatorapp.exe", "calc.exe"),
    "vscode": ("code.exe",),
    "vs code": ("code.exe",),
    "visual studio code": ("code.exe",),
    "spotify": ("spotify.exe",),
    "whatsapp": ("whatsapp.exe", "whatsapp.root.exe"),
    "telegram": ("telegram.exe",),
    "discord": ("discord.exe",),
    "paint": ("mspaint.exe",),
    "cmd": ("cmd.exe", "windowsterminal.exe"),
    "powershell": ("powershell.exe", "pwsh.exe", "windowsterminal.exe"),
    "terminal": ("windowsterminal.exe", "powershell.exe"),
    "vlc": ("vlc.exe",),
    "excel": ("excel.exe",),
    "word": ("winword.exe",),
    "powerpoint": ("powerpnt.exe",),
    "settings": ("systemsettings.exe",),
}


def _list_user_windows() -> List[Tuple[int, str, str, bool]]:
    """Return visible top-level user windows in Z-order: [(hwnd, title, proc_name, is_minimized)], excluding DesktopPetAI."""
    if sys.platform != "win32":
        return []
    try:
        import psutil
        import win32gui
        import win32process

        my_pid = os.getpid()
        results: List[Tuple[int, str, str, bool]] = []
        GWL_EXSTYLE = -20
        WS_EX_TOOLWINDOW = 0x00000080
        WS_EX_APPWINDOW = 0x00040000

        def _cb(hwnd, _):
            if not win32gui.IsWindowVisible(hwnd):
                return
            title = (win32gui.GetWindowText(hwnd) or "").strip()
            if not title:
                return
            cls = win32gui.GetClassName(hwnd) or ""
            if cls in _SKIP_WINDOW_CLASSES:
                return
            ex_style = win32gui.GetWindowLong(hwnd, GWL_EXSTYLE)
            if (ex_style & WS_EX_TOOLWINDOW) and not (ex_style & WS_EX_APPWINDOW):
                return
            _, pid = win32process.GetWindowThreadProcessId(hwnd)
            if not pid or pid == my_pid:
                return
            try:
                pname = psutil.Process(pid).name()
            except Exception:
                pname = ""
            if pname.lower() == "desktoppetai.exe":
                return
            is_min = bool(win32gui.IsIconic(hwnd))
            results.append((hwnd, title, pname, is_min))

        win32gui.EnumWindows(_cb, None)
        return results
    except Exception:
        return []


def get_live_pc_context(max_windows: int = 10) -> str:
    """Build a compact 1-line live summary of currently open Windows apps for the AI planner."""
    wins = _list_user_windows()
    if not wins:
        return ""
    active = next((w for w in wins if not w[3]), wins[0])
    seen: List[str] = []
    for _hwnd, title, pname, is_min in wins:
        short_title = title[:42]
        entry = f"{short_title} ({pname})" if pname else short_title
        if is_min:
            entry += " [minimized]"
        if entry not in seen:
            seen.append(entry)
        if len(seen) >= max_windows:
            break
    return f"Active user window: {active[1][:50]} ({active[2]}) | Open windows: {'; '.join(seen)}"


def _window_matches_app(title: str, proc_name: str, app_hint: str) -> bool:
    key = (app_hint or "").lower().strip()
    if not key:
        return False
    t_low = (title or "").lower()
    p_low = (proc_name or "").lower()
    p_stem = p_low[:-4] if p_low.endswith(".exe") else p_low
    if key in t_low or key in p_stem:
        return True
    for exe in _CLOSE_EXE_ALIASES.get(key, ()):
        if p_low == exe.lower():
            return True
    return False


def _control_user_window(target: str) -> Tuple[bool, str]:
    """Minimize, maximize, or close the real active user window (or named app) — NEVER DesktopPetAI itself."""
    if sys.platform != "win32":
        return False, "Window control is supported on Windows."
    parts = (target or "").split("|", 1)
    verb = parts[0].strip().lower()
    app_hint = parts[1].strip() if len(parts) > 1 else ""

    wins = _list_user_windows()
    chosen = None
    if app_hint:
        for w in wins:
            if _window_matches_app(w[1], w[2], app_hint):
                chosen = w
                break
        if chosen is None:
            return False, f"Could not find an open window for {app_hint}."
    else:
        for w in wins:
            if verb in ("minimize", "close") and w[3]:
                continue
            chosen = w
            break
        if chosen is None and wins:
            chosen = wins[0]

    if chosen is None:
        return False, "No active user window found."

    hwnd, title, _pname, _is_min = chosen
    user32 = ctypes.windll.user32
    short_name = title.split(" - ")[-1][:36] if " - " in title else title[:36]
    if verb == "minimize":
        user32.ShowWindow(hwnd, 6)  # SW_MINIMIZE
        return bool(user32.IsIconic(hwnd)), f"Minimize requested for {short_name}"
    if verb == "maximize":
        user32.ShowWindow(hwnd, 3)  # SW_MAXIMIZE
        return bool(user32.IsZoomed(hwnd)), f"Maximize requested for {short_name}"
    if verb == "close":
        user32.PostMessageW(hwnd, 0x0010, 0, 0)  # WM_CLOSE
        time.sleep(.25)
        return not user32.IsWindow(hwnd), f"Close requested for {short_name}"
    return False, f"Unsupported window action: {verb}"


def _focus_named_app(app_name: str) -> Tuple[bool, str]:
    """Bring an already-open app window to the foreground (restoring it if minimized)."""
    if sys.platform != "win32":
        return False, "Window switching is supported on Windows."
    wins = _list_user_windows()
    for hwnd, title, pname, is_min in wins:
        if _window_matches_app(title, pname, app_name):
            user32 = ctypes.windll.user32
            if is_min:
                user32.ShowWindow(hwnd, 9)  # SW_RESTORE
            try:
                user32.SetForegroundWindow(hwnd)
            except Exception:
                pass
            return user32.GetForegroundWindow()==hwnd, f"Switch requested for {title[:40]}"
    return False, f"{app_name.title()} is not currently open."


def _list_open_windows_summary() -> Tuple[bool, str]:
    wins = _list_user_windows()
    if not wins:
        return True, "Abhi koi user window khula nahi hai."
    names: List[str] = []
    for _hwnd, title, _pname, is_min in wins[:10]:
        short = title[:36] + (" (minimized)" if is_min else "")
        if short not in names:
            names.append(short)
    return True, "Open windows: " + ", ".join(names)


def _close_named_app(app_name: str) -> Tuple[bool, str]:
    """Reliably close standard desktop apps, Electron apps, and Microsoft Store UWP apps (e.g. WhatsApp)."""
    if sys.platform != "win32":
        return False, "Closing apps is supported on Windows."
    key = (app_name or "").lower().strip()
    if not key:
        return False, "Invalid app name."

    user32 = ctypes.windll.user32
    matches = [hwnd for hwnd,title,pname,_ in _list_user_windows()
               if _window_matches_app(title,pname,key)]
    if not matches:
        return False, f"No matching window for {app_name}"
    for hwnd in matches:
        user32.PostMessageW(hwnd, 0x0010, 0, 0)
    for _ in range(10):
        if not any(user32.IsWindow(hwnd) for hwnd in matches):
            return True, f"Closed {app_name} windows"
        time.sleep(.08)
    return False, "Window still open. Check for a save prompt."


def _find_and_open_file(query: str, search_roots: Optional[List[Path]] = None) -> Tuple[bool, str]:
    q = (query or "").lower().strip()
    if not q:
        return False, "No file name specified."
    roots = search_roots or [
        Path.home() / "Downloads",
        Path.home() / "Desktop",
        Path.home() / "Documents",
        Path.home() / "Pictures",
        Path.home() / "Music",
        Path.home() / "Videos",
    ]
    best: Optional[Tuple[int, float, Path]] = None
    for root in roots:
        if not root.exists():
            continue
        try:
            for item in root.iterdir():
                candidates = [item]
                if item.is_dir() and not item.name.startswith("."):
                    try:
                        candidates.extend(list(item.iterdir())[:80])
                    except Exception:
                        pass
                for c in candidates:
                    if not c.is_file():
                        continue
                    name_low = c.name.lower()
                    if q in name_low:
                        score = 2 if c.stem.lower() == q else (1 if name_low.startswith(q) else 0)
                        mtime = c.stat().st_mtime
                        if best is None or (score, mtime) > (best[0], best[1]):
                            best = (score, mtime, c)
        except Exception:
            continue
    if best is None:
        return False, f"No file matching '{query}' found in user folders."
    target_file = best[2]
    if sys.platform == "win32":
        os.startfile(str(target_file))
    return True, f"Opened file: {target_file.name}"


def _start_quick_timer(spec: str) -> Tuple[bool, str]:
    parts = (spec or "").split("|", 1)
    try:
        secs = max(1, min(86400, int(parts[0].strip())))
    except ValueError:
        return False, "Invalid timer duration."
    label = parts[1].strip() if len(parts) > 1 and parts[1].strip() else ""

    def _on_done():
        msg = f"Timer complete! ({label})" if label else "Timer complete!"
        if _TIMER_CALLBACK is not None:
            try:
                _TIMER_CALLBACK(msg)
            except Exception:
                pass

    t = threading.Timer(secs, _on_done)
    t.daemon = True
    t.start()
    if secs >= 60 and secs % 60 == 0:
        dur = f"{secs // 60} min"
    else:
        dur = f"{secs} sec"
    return True, f"Timer set for {dur}" + (f" ({label})" if label else "")


def _handle_clipboard(mode: str) -> Tuple[bool, str]:
    try:
        from PySide6.QtGui import QGuiApplication
        cb = QGuiApplication.clipboard()
        if cb is None:
            return False, "Clipboard unavailable."
        if mode == "clear":
            cb.clear()
            return True, "Clipboard cleared"
        txt = (cb.text() or "").strip()
        if not txt:
            return True, "Clipboard is empty."
        preview = txt if len(txt) <= 120 else txt[:117] + "..."
        return True, f"Clipboard: {preview}"
    except Exception as exc:
        return False, f"Clipboard error: {exc}"


def parse_pc_commands(text: str, routines: str = "") -> List[PCAction]:
    """Layer 1 + Layer 3 parser supporting single commands, learned commands, and multi-command splits."""
    if pc_plus.blocked(text):
        return []
    raw = _clean(text)
    if not raw:
        return []
    for line in (routines or "").splitlines():
        name,sep,body = line.partition("=")
        if sep and name.strip().casefold() == raw.strip(" .!").casefold():
            return parse_pc_commands(body.strip())
    if not re.match(r"^(type|likho|dictate)\s",raw,re.I):
        raw = pc_plus.normalize(raw)
        raw = re.sub(r"^coding ka mood hai,?\s+", "", raw, flags=re.I)
        special = pc_plus.extra(raw)
        if special:
            return [special]
    # 1. Check Layer 3 learned cache first for exact multi-action phrases
    learned = lookup_learned_command(raw)
    if learned:
        return learned
    # 2. Try splitting compound commands BEFORE unanchored single-command regexes
    #    (skip for explicit dictation/type commands so typed sentences stay intact)
    low = raw.lower().strip()
    if not re.match(r"^(?:type|likho|dictate)\s+", low):
        parts = [
            seg.strip(" .!?")
            for seg in re.split(r"\s+(?:aur phir|and then|aur|and|phir|then|also)\s+|,\s*", raw, flags=re.IGNORECASE)
            if seg.strip()
        ]
        if 2 <= len(parts) <= 8:
            actions: List[PCAction] = []
            all_ok = True
            for part in parts:
                act = parse_pc_command(part)
                if act is None:
                    all_ok = False
                    break
                actions.append(act)
            if all_ok and actions:
                return actions
        if len(parts)>1:
            return []
    # 3. Fall back to single-command parser
    single = parse_pc_command(raw)
    return [single] if single is not None else []


# ---------------------------------------------------------------------------
# Layer 3: Self-Learning Offline Command Cache (0 API on repeat phrases)
# ---------------------------------------------------------------------------

def _normalize_cache_key(text: str) -> str:
    cleaned = _clean(text).lower()
    cleaned = re.sub(r"[^a-z0-9ऀ-ॿ\s]+", " ", cleaned)
    return re.sub(r"\s+", " ", cleaned).strip()


def get_learned_commands_path(custom_dir: Optional[Path] = None) -> Path:
    from src.config import get_settings_path
    return get_settings_path(custom_dir).parent / "learned_commands.json"


def load_learned_commands(custom_dir: Optional[Path] = None) -> Dict[str, List[dict]]:
    path = get_learned_commands_path(custom_dir)
    if not path.exists():
        return {}
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        return data if isinstance(data, dict) else {}
    except Exception:
        return {}


def save_learned_command(
    phrase: str,
    actions: List[PCAction],
    custom_dir: Optional[Path] = None,
) -> bool:
    """Persist an AI-resolved phrase -> whitelisted actions mapping for future 0-API runs."""
    key = _normalize_cache_key(phrase)
    if not key or len(key) < 3 or len(key) > 120 or not actions:
        return False
    # Never cache dynamic one-off dictation or arbitrary web/file queries
    if any(a.kind in ("type_text", "quick_math", "timer") for a in actions):
        return False
    try:
        data = load_learned_commands(custom_dir)
        data[key] = [
            {"kind": a.kind, "target": a.target, "label": a.label}
            for a in actions[:4]
        ]
        # Keep cache compact (latest 150 phrases)
        if len(data) > 150:
            for old_k in list(data.keys())[:-150]:
                del data[old_k]
        path = get_learned_commands_path(custom_dir)
        path.write_text(json.dumps(data, indent=2, ensure_ascii=False), encoding="utf-8")
        return True
    except Exception:
        return False


def lookup_learned_command(
    phrase: str,
    custom_dir: Optional[Path] = None,
) -> List[PCAction]:
    """Return validated PCActions from the local learned cache, or [] if not found."""
    key = _normalize_cache_key(phrase)
    if not key:
        return []
    data = load_learned_commands(custom_dir)
    raw_list = data.get(key)
    if not isinstance(raw_list, list):
        return []
    actions: List[PCAction] = []
    for item in raw_list[:4]:
        if isinstance(item, dict):
            act = validate_ai_action(item)
            if act is not None:
                actions.append(act)
    return actions


def clear_learned_commands(custom_dir: Optional[Path] = None) -> None:
    path = get_learned_commands_path(custom_dir)
    if path.exists():
        path.unlink(missing_ok=True)


# ---------------------------------------------------------------------------
# Strict Whitelist Guard for AI-Generated Actions
# ---------------------------------------------------------------------------

def validate_ai_action(raw: dict) -> Optional[PCAction]:
    """Validate and sanitize an AI-produced action dict against the strict PCAction whitelist."""
    kind = str(raw.get("kind", "")).strip().lower()
    if kind not in ALLOWED_ACTION_KINDS:
        return None
    target = str(raw.get("target", "")).strip()
    label = str(raw.get("label", "")).strip()[:80]

    # Enforce strict per-kind validation & confirmation gates
    if kind == "open_app":
        low = target.lower()
        if low in APP_ALIASES:
            disp, cmd = APP_ALIASES[low]
            return PCAction("open_app", cmd, label or f"Open {disp}")
        installed = _find_installed_app(low)
        if installed is not None:
            disp, lnk = installed
            return PCAction("open_app", lnk, label or f"Open {disp}")
        if low in SITE_ALIASES:
            disp, url = SITE_ALIASES[low]
            return PCAction("open_url", url, label or f"Open {disp}")
        return None

    if kind == "close_app":
        if not target or len(target) > 40:
            return None
        return PCAction("close_app", target, f"Close {target}", needs_confirm=True)

    if kind == "open_url":
        if not target.startswith(("http://", "https://")) or any(c in target for c in ('"', "'", "`", ";", "|", "\n")):
            return None
        return PCAction("open_url", target, label or "Open website")

    if kind == "open_folder":
        folder_map = {k.lower(): v[1] for k, v in FOLDER_ALIASES.items()}
        norm = folder_map.get(target.lower())
        if not norm:
            return None
        return PCAction("open_folder", norm, label or f"Open {norm} folder")

    if kind in ("play_youtube", "play_music", "search_youtube", "search_web", "find_file", "type_text"):
        if not target or len(target) > 160:
            return None
        return PCAction(kind, target, label or f"{kind.replace('_', ' ').title()}: {target[:28]}")

    if kind == "volume":
        if target not in ("up", "down", "mute", "unmute") and not (re.fullmatch(r"[0-9]{1,3}",target) and int(target)<=100):
            return None
        return PCAction("volume", target, label or f"Volume {target}")

    if kind == "media":
        if target not in ("play_pause", "next", "prev"):
            return None
        return PCAction("media", target, label or f"Media {target}")

    if kind == "brightness":
        if target not in ("up", "down") and not (target.isdigit() and 5 <= int(target) <= 100):
            return None
        return PCAction("brightness", target, label or f"Brightness {target}")

    if kind in ("wifi", "bluetooth"):
        if target not in ("on", "off", "settings"):
            return None
        return PCAction(kind, target, label or f"{kind.title()} {target}")

    if kind == "window":
        w_parts = target.split("|", 1)
        w_verb = w_parts[0].strip().lower()
        w_app = w_parts[1].strip()[:40] if len(w_parts) > 1 else ""
        if w_verb not in ("minimize", "maximize", "close"):
            return None
        norm_target = f"{w_verb}|{w_app}" if w_app else w_verb
        return PCAction("window", norm_target, f"{w_verb.title()} {w_app or 'window'}", needs_confirm=(w_verb == "close"))

    if kind == "focus_app":
        if not target or len(target) > 40:
            return None
        return PCAction("focus_app", target, label or f"Switch to {target}")

    if kind == "list_windows":
        return PCAction("list_windows", "", label or "List open windows")

    if kind == "hotkey":
        if target not in HOTKEY_SPECS:
            return None
        return PCAction("hotkey", target, label or HOTKEY_SPECS[target][1])

    if kind == "timer":
        secs_str = target.split("|", 1)[0].strip()
        if not secs_str.isdigit() or not (1 <= int(secs_str) <= 86400):
            return None
        return PCAction("timer", target, label or f"Set timer ({secs_str}s)")

    if kind == "clipboard":
        if target not in ("read", "clear"):
            return None
        return PCAction("clipboard", target, label or f"Clipboard {target}")

    if kind == "time_date":
        if target not in ("time", "date"):
            return None
        return PCAction("time_date", target, label or f"Check {target}")

    if kind in ("screenshot", "status"):
        return PCAction(kind, "", label or kind.title())

    if kind == "lock":
        return PCAction("lock", "", "Lock Windows screen", needs_confirm=True)

    if kind == "power":
        if target not in ("shutdown", "restart", "sleep", "cancel"):
            return None
        return PCAction("power", target, f"Power: {target}", needs_confirm=(target != "cancel"))

    return None
