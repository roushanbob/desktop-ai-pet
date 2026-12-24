"""Accurate local clock, timezone awareness, and Hindi/Hinglish/English natural time parser."""

from __future__ import annotations

import re
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from typing import Optional

from src import hinglish


@dataclass(frozen=True)
class ParsedTime:
    dt_local: datetime
    dt_utc: datetime
    unix_utc: float
    iso_local: str
    iso_utc: str
    timezone_label: str
    source: str


_PERIOD_MORNING = ("subah", "subha", "savere", "morning", "सुबह", "सवेरे")
_PERIOD_AFTERNOON = ("dopahar", "dopehar", "afternoon", "दोपहर")
_PERIOD_EVENING = ("shaam", "sham", "evening", "शाम")
_PERIOD_NIGHT = ("raat", "rat", "night", "रात")


def _build_parsed(dt_local: datetime, source: str) -> ParsedTime:
    if dt_local.tzinfo is None:
        dt_local = dt_local.replace(tzinfo=ClockService.now_local().tzinfo)
    dt_utc = dt_local.astimezone(timezone.utc)
    return ParsedTime(
        dt_local=dt_local,
        dt_utc=dt_utc,
        unix_utc=dt_utc.timestamp(),
        iso_local=dt_local.isoformat(timespec="seconds"),
        iso_utc=dt_utc.isoformat(timespec="seconds"),
        timezone_label=ClockService.timezone_label(dt_local),
        source=source,
    )


class ClockService:
    """Provides accurate local/UTC time context and natural language time resolution."""

    @staticmethod
    def now_local() -> datetime:
        return datetime.now().astimezone()

    @staticmethod
    def now_utc() -> datetime:
        return datetime.now(timezone.utc)

    @staticmethod
    def timezone_label(dt: Optional[datetime] = None) -> str:
        cur = dt if dt is not None else ClockService.now_local()
        tzname = cur.tzname() or "Local"
        offset = cur.utcoffset()
        if offset is None:
            return tzname
        total_minutes = int(offset.total_seconds() // 60)
        sign = "+" if total_minutes >= 0 else "-"
        total_minutes = abs(total_minutes)
        hours, mins = divmod(total_minutes, 60)
        return f"{tzname} (UTC{sign}{hours:02d}:{mins:02d})"

    @staticmethod
    def format_prompt_context(now: Optional[datetime] = None) -> str:
        cur = now if now is not None else ClockService.now_local()
        time_str = cur.strftime("%I:%M %p").lstrip("0")
        date_str = cur.strftime("%A, %d %B %Y")
        tz_str = ClockService.timezone_label(cur)
        return f"Current local time: {date_str}, {time_str} ({tz_str})."

    @staticmethod
    def format_time_for_speech(dt: datetime, language: str = "hinglish") -> str:
        hour24 = dt.hour
        hour12 = hour24 % 12 or 12
        minute = dt.minute
        time_core = f"{hour12}:{minute:02d}" if minute else f"{hour12}"
        lang = (language or "hinglish").lower()

        if lang == "english":
            ampm = "AM" if hour24 < 12 else "PM"
            return f"{hour12}:{minute:02d} {ampm}"

        if lang == "hindi":
            if 4 <= hour24 < 12:
                period = "सुबह"
            elif 12 <= hour24 < 16:
                period = "दोपहर"
            elif 16 <= hour24 < 20:
                period = "शाम"
            else:
                period = "रात"
            return f"{period} {time_core} बजे"

        # Hinglish
        if 4 <= hour24 < 12:
            period = "subah"
        elif 12 <= hour24 < 16:
            period = "dopahar"
        elif 16 <= hour24 < 20:
            period = "shaam"
        else:
            period = "raat"
        return f"{period} {time_core} baje"

    @staticmethod
    def parse_natural_time(expr: str, now: Optional[datetime] = None) -> Optional[ParsedTime]:
        """Parse ISO-8601, relative duration, or Hindi/Hinglish/English clock time into ParsedTime."""
        if not expr or not expr.strip():
            return None
        base = now if now is not None else ClockService.now_local()
        if base.tzinfo is None:
            base = base.replace(tzinfo=ClockService.now_local().tzinfo)

        raw = expr.strip()

        # 1. Direct ISO-8601 timestamp
        iso_candidate = raw.replace("Z", "+00:00")
        try:
            dt = datetime.fromisoformat(iso_candidate)
            if dt.tzinfo is None:
                dt = dt.replace(tzinfo=base.tzinfo)
            else:
                dt = dt.astimezone(base.tzinfo)
            return _build_parsed(dt, "iso")
        except ValueError:
            pass

        lowered = " ".join(raw.lower().split())
        # Normalize Hinglish half/1.5/2.5 hour phrases anywhere in text
        norm = re.sub(
            r"\b(?:adha|aadha|adhe|aadhe|आधा|आधे|half(?: an)?)\s+(?:ghanta|ghante|घंटा|घंटे|hour|hours|hr|hrs)\b",
            "30 minute",
            lowered,
        )
        norm = re.sub(
            r"\b(?:dedh|derh|डेढ़|डेढ|1\.5)\s+(?:ghanta|ghante|घंटा|घंटे|hour|hours|hr|hrs)\b",
            "90 minute",
            norm,
        )
        norm = re.sub(
            r"\b(?:dhai|ढाई|2\.5)\s+(?:ghanta|ghante|घंटा|घंटे|hour|hours|hr|hrs)\b",
            "150 minute",
            norm,
        )
        # Convert word numbers (ek, do, panch, दस, etc.) to digits
        norm = " ".join(hinglish.number(tok) for tok in norm.split())

        # 2. Relative duration (e.g. "10 minute baad", "in 2 hours 15 mins", "30 sec")
        rel_matches = list(
            re.finditer(
                r"(\d+)\s*(seconds?|secs?|sec|सेकंड|minutes?|mins?|min|मिनट|hours?|hrs?|hr|ghante|ghanta|घंटे|घंटा|days?|din|दिन)\b",
                norm,
            )
        )
        if rel_matches and not re.search(r"\b(baje|bje|am|pm|बजे)\b", norm):
            delta = timedelta()
            for m in rel_matches:
                qty = int(m.group(1))
                unit = m.group(2)
                if unit.startswith(("sec", "सेकंड")):
                    delta += timedelta(seconds=qty)
                elif unit.startswith(("min", "मिनट")):
                    delta += timedelta(minutes=qty)
                elif unit.startswith(("h", "ghant", "घंट")):
                    delta += timedelta(hours=qty)
                elif unit.startswith(("d", "दिन")):
                    delta += timedelta(days=qty)
            if delta.total_seconds() > 0:
                return _build_parsed(base + delta, "relative")

        # 3. Absolute / day-qualified clock time (supports saade/sava/paune via src.hinglish.clock)
        norm = hinglish.clock(norm)
        day_offset: Optional[int] = None
        if re.search(r"\b(parso|parson|day after tomorrow|परसों)\b", norm):
            day_offset = 2
        elif re.search(r"\b(kal|tomorrow|कल)\b", norm):
            day_offset = 1
        elif re.search(r"\b(aaj|aj|today|आज)\b", norm):
            day_offset = 0

        period: Optional[str] = None
        if any(p in norm for p in _PERIOD_MORNING):
            period = "morning"
        elif any(p in norm for p in _PERIOD_AFTERNOON):
            period = "afternoon"
        elif any(p in norm for p in _PERIOD_EVENING):
            period = "evening"
        elif any(p in norm for p in _PERIOD_NIGHT):
            period = "night"

        time_match = re.search(
            r"(?<!\d)(\d{1,2})(?::(\d{2}))?\s*(a\.?m\.?|p\.?m\.?|baje|bje|बजे)?(?!\d)",
            norm,
        )
        if not time_match:
            return None

        hour = int(time_match.group(1))
        minute = int(time_match.group(2) or 0)
        suffix = (time_match.group(3) or "").replace(".", "")

        if hour > 23 or minute > 59:
            return None

        explicit_ampm = suffix in ("am", "pm")
        if suffix == "pm" and 1 <= hour <= 11:
            hour += 12
        elif suffix == "am" and hour == 12:
            hour = 0
        elif not explicit_ampm and hour <= 12:
            if period == "morning":
                if hour == 12:
                    hour = 0
            elif period == "afternoon":
                if 1 <= hour <= 6:
                    hour += 12
            elif period in ("evening", "night"):
                if 1 <= hour <= 11:
                    hour += 12
                elif hour == 12 and period == "night":
                    hour = 0

        target_date = base.date() + timedelta(days=day_offset if day_offset is not None else 0)
        candidate = datetime(
            target_date.year,
            target_date.month,
            target_date.day,
            hour,
            minute,
            0,
            tzinfo=base.tzinfo,
        )

        # If no day was specified and time already passed today, roll forward smartly
        if day_offset is None and candidate <= base:
            if not explicit_ampm and period is None and hour < 12:
                pm_candidate = candidate + timedelta(hours=12)
                if pm_candidate > base:
                    return _build_parsed(pm_candidate, "clock")
            candidate = candidate + timedelta(days=1)

        return _build_parsed(candidate, "clock")
