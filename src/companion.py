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


def days(s):
    try:
        return max(1,(date.today()-date.fromisoformat(s.since)).days+1)
    except (TypeError, ValueError):
        return 0


def award(s, event, today=None):
    if not s.friendship:
        return 0
    day = (today or date.today()).isoformat()
    points = {"chat":10, "voice":10, "focus":25, "task":30, "goal":50}[event]
    if not s.since:
        s.since = day
    if s.last_day != day:
        s.last_day = day
        points += 20
    before = s.xp
    s.xp = min(9900, before + points)
    return s.xp - before


def in_hours(hour, start, end):
    if start == end:
        return True
    return start <= hour < end if start < end else hour >= start or hour < end


def category(s, snap, process):
    if not snap or snap.is_fullscreen:
        return None
    text = (process + " " + snap.title).casefold()
    from src.privacy import PRIVATE
    excluded = (s.ignore_apps + "\n" + s.blocked_apps).splitlines() + list(PRIVATE)
    if any(key.strip().casefold() in text for key in excluded if key.strip()):
        return None
    if "youtube" in text:
        return "video"
    if any(k in text for k in ("code.exe","pycharm","visual studio","vs code","jupyter","cursor.exe")):
        return "code"
    return "study" if snap.activity_mood == "coding" else "other"


def current_category(s, own):
    import sys
    if sys.platform != "win32":
        return None
    import ctypes, win32process, psutil
    from ctypes import wintypes
    from src.ghost_mode import detect_foreground_window
    class LastInput(ctypes.Structure):
        _fields_ = [("size",wintypes.UINT), ("tick",wintypes.DWORD)]
    info = LastInput(ctypes.sizeof(LastInput),0)
    if not ctypes.windll.user32.GetLastInputInfo(ctypes.byref(info)):
        return None
    if ((ctypes.windll.kernel32.GetTickCount()-info.tick) & 0xffffffff) >= 300000:
        return None
    snap = detect_foreground_window(own)
    if not snap:
        return None
    proc = psutil.Process(win32process.GetWindowThreadProcessId(snap.hwnd)[1]).name()
    return category(s, snap, proc)


class Coach:
    """Learn usual study hours from distinct local days with ten active minutes."""
    def __init__(self):
        self.last_tip = None
        self.focus_until = 0
        self.reset()

    def reset(self):
        self.kind = None
        self.duration = self.active = 0
        self.last_tick = None
        self.slot = ""
        self.study = 0
        self.offered = set()

    def start_focus(self, minutes):
        self.focus_until = time.monotonic()+minutes*60

    def sample(self, s, kind, now):
        gap = (now-self.last_tick).total_seconds() if self.last_tick else 0
        if not s.tracking or not kind or gap < 0 or gap > 90:
            self.reset()
            return "", False
        self.last_tick = now
        self.active += gap
        changed = False
        if self.kind != kind:
            self.duration = 0
            self.kind = kind
        else:
            self.duration += gap
        key = str(now.hour)
        day = now.date().isoformat()
        if self.slot != day+"-"+key:
            self.slot = day+"-"+key
            self.study = 0
            self.offered.clear()
        cutoff = (now.date()-timedelta(days=28)).isoformat()
        if self.study == 0:
            recent = {k:[d for d in dates if d >= cutoff] for k, dates in s.study_hours.items()}
            recent = {k:dates for k, dates in recent.items() if dates}
            if recent != s.study_hours:
                s.study_hours = recent
                changed = True
        history = s.study_hours.get(key, [])
        if kind in ("study","code"):
            self.study += gap
            if self.study >= 600 and day not in history:
                s.study_hours[key] = history + [day]
                changed = True
        if (not s.suggestions or s.dnd or self.focus_until or
            not in_hours(now.hour,s.work_start,s.work_end) or
            (self.last_tip and (now-self.last_tip).total_seconds() < s.frequency*60)):
            return "", changed
        choices = [
            ("break", kind=="code" and self.duration>=5400, "90 min coding. Break lein?", "Time for a coding break?"),
            ("video", kind=="video" and self.duration>=1800, "Focus karein? Type /focus", "Try a focus timer • /focus"),
            ("water", s.water_minutes and self.active>=s.water_minutes*60, "Thoda paani pi lo", "Time for water"),
            ("study", kind=="other" and len(set(history)-{day})>=3, "Aapka usual study time hai", "Your usual study hour"),
            ("late", now.hour>=23 or now.hour<5, "Kaafi late hai. Rest karein?", "Late night. Time to rest?"),
            ("help", kind=="code" and self.duration>=60, "Coding mein help chahiye?", "Want coding help?")]
        for tag, ok, hi, en in choices:
            if ok and (tag not in self.offered or tag=="water"):
                self.offered.add(tag)
                self.last_tip = now
                if tag=="water":
                    self.active = 0
                return (en if s.language=="English" else hi), changed
        return "", changed


def reminder(line):
    stamp = datetime.strptime(line[:16], "%Y-%m-%d %H:%M")
    if not line[16:].strip() or len(line)>140:
        raise ValueError("Add a short reminder")
    return stamp, line[16:].strip()


def due(s, now):
    from src.smart_reminders import entries, following
    for line,stamp,repeat,msg in sorted(entries(s.reminders),key=lambda e:e[1]):
        if stamp>now:
            break
        rows=s.reminders.splitlines()
        rows.remove(line)
        upcoming=following(stamp,repeat,now)
        if upcoming:
            rows.append(f"{upcoming:%Y-%m-%d %H:%M} [{repeat}] {msg}")
        s.reminders="\n".join(rows)
        return msg
    return ""


def local_command(text):
    return re.fullmatch(r"/(focus|stopfocus|buddy|recap|continue|remind|tasks|done|task|goal|dnd)(?:\s+(.*))?",
                        text.strip(), re.I)
