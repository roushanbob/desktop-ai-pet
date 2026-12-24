"""Optional PC command suggestions. No window context or automatic learning."""

from __future__ import annotations

import json
import logging
import re
from dataclasses import dataclass, field, replace
from typing import List, Optional

from src import compat, pc_control
from src.config import AppSettings

logger = logging.getLogger(__name__)

# Fast heuristic pre-filter so normal Q&A ("what is photosynthesis", "write python code")
# skips the planner with zero extra latency/API calls.
_PC_INTENT_HINT_RE = re.compile(
    r"\b("
    r"open|launch|start|close|band|kholo|khol|chala|chalao|play|bajao|pause|resume|next|prev|skip|"
    r"volume|awaaz|awaz|sound|mute|unmute|loud|quiet|dheemi|tez|kam|badhao|"
    r"bright|brightness|screen|roshni|chubh|dim|dark|light|"
    r"wifi|wi-fi|bluetooth|hotspot|internet|network|"
    r"tab|window|minimize|maximize|desktop|switch|alt|"
    r"screenshot|snap|capture|battery|cpu|ram|status|"
    r"timer|alarm|remind|minute|min|second|sec|"
    r"file|folder|download|downloads|documents|pictures|resume|pdf|find|dhoondo|dhundo|"
    r"clipboard|copy|paste|save|refresh|reload|"
    r"shutdown|restart|reboot|sleep|lock|power|"
    r"youtube|yt|spotify|chrome|browser|google|gmail|whatsapp|telegram|discord|vscode|notepad|calc|excel|word|vlc|paint|settings|terminal|powershell|"
    r"type|likho|dictate|search|mood|padhai|study|focus|chill|night|sone|kaam"
    r")\b",
    re.IGNORECASE,
)

_PLANNER_SYSTEM_PROMPT = """You are a strict Windows PC Action Router for an AI desktop companion.
Given a user request (English, Hinglish, or Hindi), decide whether the user wants to control their PC right now OR just have a normal chat/Q&A.

Return ONLY valid JSON matching ONE of these two formats:
1) Normal chat / question / coding help / general talk (NOT a PC action):
   {"mode": "chat", "actions": [], "reply": ""}
2) PC control action(s) (1 to 3 safe whitelisted actions):
   {
     "mode": "actions",
     "reply": "Short friendly Hinglish confirmation (1 sentence)",
     "actions": [
       {"kind": "<allowed_kind>", "target": "<value>", "label": "<short label>"}
     ]
   }

ALLOWED action kinds & target formats (NEVER invent other kinds or shell commands):
- "open_app": app name or alias (e.g. "chrome", "notepad", "vscode", "spotify", "whatsapp", "telegram", "discord", "calculator", "settings", "explorer")
- "open_url": full https:// URL (e.g. "https://www.youtube.com", "https://mail.google.com")
- "open_folder": one of "Downloads", "Desktop", "Documents", "Pictures", "Music", "Videos"
- "play_youtube": video/music search query to auto-play on YouTube
- "play_music": song/artist query to play on Spotify or YouTube
- "search_youtube": query to search on YouTube
- "search_web": query to search on Google
- "volume": "up" | "down" | "mute" | "unmute" | "0".."100"
- "media": "play_pause" | "next" | "prev"
- "brightness": "up" | "down" | "5".."100" (percentage string)
- "wifi": "on" | "off" | "settings"
- "bluetooth": "on" | "off" | "settings"
- "focus_app": open app name to bring to front (e.g. "whatsapp", "chrome", "vscode")
- "list_windows": "" (list currently open apps/windows)
- "timer": "<seconds>" or "<seconds>|<label>" (e.g. "300|chai")
- "find_file": filename keyword to find and open from user folders (e.g. "resume")
- "screenshot": ""
- "status": ""
- "time_date": "time" | "date"

Rules:
- If the user asks a knowledge question ("what is...", "explain...", "how to...", "write code..."), ALWAYS return {"mode": "chat", "actions": [], "reply": ""}.
- Only return "actions" when the user clearly wants an action performed on their PC (including implicit comfort requests like "screen aankhon mein chubh rahi hai" -> brightness down, or mood setups like "padhai ka mood banao" -> play_youtube study lofi + brightness 70).
- Whenever the user asks to PLAY a song, music, or video (e.g. "Honey Singh ka song chalao", "gaana bajao", "play Kesariya"), ALWAYS use "play_youtube" so the top video starts playing directly (use "search_youtube" ONLY when the user explicitly asks to search without playing).
- Output ONLY raw JSON. No markdown fences, no commentary.
"""


@dataclass
class AIPlanResult:
    mode: str = "chat"  # "chat" | "actions"
    actions: List[pc_control.PCAction] = field(default_factory=list)
    reply: str = ""


def looks_like_possible_pc_intent(text: str) -> bool:
    """Fast local pre-filter to avoid calling the AI planner on pure Q&A prompts."""
    cleaned = pc_control._clean(text)
    if pc_control.pc_plus.blocked(text) or not cleaned or len(cleaned) > 220:
        return False
    low = cleaned.lower().strip()
    # Explicit knowledge/coding question prefixes -> straight to normal chat
    if re.match(r"^(?:what is|who is|why is|explain|define|write a|code a|how does|tell me about)\b", low):
        if not any(k in low for k in ("time", "date", "battery", "cpu", "ram", "clipboard")):
            return False
    return bool(_PC_INTENT_HINT_RE.search(low))


def parse_ai_plan_json(raw_text: str) -> AIPlanResult:
    """Parse and strictly validate Gemini JSON output into safe whitelisted PCActions."""
    text = (raw_text or "").strip()
    if not text:
        return AIPlanResult(mode="chat")

    # Strip accidental markdown code fences if present
    if text.startswith("```"):
        text = re.sub(r"^```(?:json)?\s*", "", text, flags=re.IGNORECASE)
        text = re.sub(r"\s*```$", "", text)

    start = text.find("{")
    end = text.rfind("}")
    if start == -1 or end == -1 or end <= start:
        return AIPlanResult(mode="chat")

    try:
        data = json.loads(text[start : end + 1])
    except Exception:
        return AIPlanResult(mode="chat")

    if not isinstance(data, dict):
        return AIPlanResult(mode="chat")

    mode = str(data.get("mode", "chat")).strip().lower()
    if mode != "actions":
        return AIPlanResult(mode="chat")

    raw_actions = data.get("actions")
    if not isinstance(raw_actions, list) or not raw_actions:
        return AIPlanResult(mode="chat")

    validated: List[pc_control.PCAction] = []
    for item in raw_actions[:4]:
        if isinstance(item, dict):
            act = pc_control.validate_ai_action(item)
            if act is not None:
                validated.append(act)

    if not validated or len(validated)>3:
        return AIPlanResult(mode="chat")

    reply = str(data.get("reply") or "").strip()[:240]
    return AIPlanResult(mode="actions", actions=validated, reply=reply)


def plan_pc_actions(
    user_text: str,
    settings: AppSettings,
    save_to_cache: bool = False,
    custom_cache_dir=None,
) -> AIPlanResult:
    """Layer 2: Ask Gemini Flash to map an unrecognized PC request to safe whitelisted actions."""
    api_key = settings.effective_api_key()
    if not api_key or not looks_like_possible_pc_intent(user_text):
        return AIPlanResult(mode="chat")

    try:
        from google.genai import types

        cfg = types.GenerateContentConfig(
            system_instruction=_PLANNER_SYSTEM_PROMPT,
            temperature=0.0,
            max_output_tokens=260,
            response_mime_type="application/json",
        )
        with compat.client_for(api_key, timeout=10000) as client:
            def _request(model_name: str) -> str:
                prompt_body = f"User request: {user_text.strip()}"
                resp = client.models.generate_content(
                    model=model_name,
                    contents=[prompt_body],
                    config=cfg,
                )
                return (getattr(resp, "text", None) or "").strip()

            raw = compat.run_text(settings, _request)

        result = parse_ai_plan_json(raw)
        # Old callers may pass cache arguments. Never learn a proposed action.
        if result.mode=="actions":
            if any(a.kind in ("type_text","clipboard","hotkey","power","lock","close_app","window") for a in result.actions):
                return AIPlanResult(mode="chat")
            result.actions = [replace(a, needs_confirm=True, label=f"AI suggestion • {a.kind} {a.target}") for a in result.actions]
        return result
    except Exception as exc:
        logger.warning("AI PC planner skipped/failed: %s", exc)
        return AIPlanResult(mode="chat")
