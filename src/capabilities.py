"""Shared inventory for chat, live voice, fallback and local help."""
import json
import re
from dataclasses import fields
from src import __version__


def inventory(settings, directory):
    descriptions = {}
    errors = []
    for path in sorted(directory.glob("*.json")):
        try:
            data = json.loads(path.read_text(encoding="utf-8-sig"))
            if not isinstance(data, dict) or not data or any(
                not name.strip() or not isinstance(value, str) or not value.strip()
                or name in descriptions for name, value in data.items()
            ):
                raise ValueError("Invalid or duplicate feature")
            descriptions.update(data)
        except (OSError, ValueError):
            errors.append(path.name)
    lines = [f"Desktop AI Pet v{__version__} | Windows"]
    lines.extend(f"{name}: {value}" for name, value in descriptions.items())
    if errors or not descriptions:
        lines.append("Incomplete feature list. Check " + (", ".join(errors) or "assets/features"))
    # Only boolean switches, never arbitrary strings, paths, keys or user content.
    switches = {f.name: getattr(settings, f.name) for f in fields(settings)
                if f.name != "setup_completed" and not f.metadata.get("private")
                and type(getattr(settings, f.name)) is bool}
    for state in (True, False):
        names = [k.removesuffix("_enabled").replace("_", " ") for k, v in switches.items() if v is state]
        lines.append(("ON" if state else "OFF") + " (settings): " + ", ".join(names))
    if settings.privacy_locked:
        lines.append("Privacy lock active. Microphone and screen sharing blocked.")
    if not settings.effective_api_key():
        lines.append("Gemini key missing. Cloud chat and voice unavailable.")
    return "\n".join(lines)


def instructions(settings, directory):
    return ("\nUse this app inventory for questions about yourself. Settings are preferences at "
            "session start, not proof of runtime success. Distinguish supported, disabled and "
            "unverified. Explain known blockers, otherwise ask for the exact error. Never assume "
            "new permissions or invent capabilities. /features in text chat lists current switches.\n"
            + inventory(settings, directory) + "\n")


def local_answer(prompt, settings, directory):
    query = " ".join(prompt.casefold().split()).rstrip(" ?!.")
    if query in ("/version", "your version", "tumhara version kya hai"):
        return f"Desktop AI Pet v{__version__}"
    if query in ("/features", "/capabilities", "show all features", "all features"):
        return inventory(settings, directory)
    if re.fullmatch(r"(?:tum|aap|tu) kya(?: kya)? (?:kar|kr) (?:sakte|sakti|sakta) (?:ho|hai|h)", query):
        intro = "Mere features aur settings neeche hain. ON ka matlab setting chalu hai. Device ya permission ki zaroorat ho sakti hai."
    elif query == "what can you do":
        intro = "These are my features and settings. Some need device support or permissions."
    else:
        return None
    return intro + "\n" + inventory(settings, directory)
