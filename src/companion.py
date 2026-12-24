"""Small local companion state. Activity samples never enter model prompts."""
from datetime import datetime, date, timedelta
import re
import time

SKINS = ("Robo", "Mochi", "Bruno", "Panda", "Ghost", "Draco")
STATES = ("idle", "listening", "thinking", "speaking", "dragging", "sleep", "coding", "surprised")
STYLES = {
    "Best Friend": "Talk like a warm, casual friend. Use occasional gentle humor.",
    "Professional": "Lead with a concise direct answer. Skip small talk.",
    "Teacher": "Explain step by step with a short worked example and a comprehension check.",
    "Funny": "Use playful reactions and light jokes when appropriate. Stay kind.",
    "Coding Buddy": "Focus on debugging, runnable code, edge cases and tests.",
    "Motivator": "Encourage progress and suggest a small achievable next step.",
    "Custom": "Follow the user's preferred communication style.",
}
TIERS = [(1,"Stranger","Basic interactions"),(6,"Friend","Happy hearts"),
         (16,"Good Friend","Personal greetings"),(31,"Best Friend","Heart shower"),
         (51,"Companion","Golden crown"),(76,"Legendary Buddy","Sparkling aura")]


def personality(s):
    style = STYLES.get(s.personality, STYLES["Best Friend"])
    if s.personality == "Custom":
        style += " " + s.custom_style[:400]
    return style


def level(s):
    return min(100, max(0,s.xp)//100 + 1) if s.friendship else 0


def tier(n):
    return next(t for t in reversed(TIERS) if t[0] <= max(n,1))


















