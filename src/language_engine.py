"""Real-time Hindi / Hinglish / English language detection, mirroring, and persistent preference tracking."""

from __future__ import annotations

import collections
import re
from typing import Deque, Optional

from src.brain_db import BrainDB
from src.roman_hindi import WORDS as ROMAN_HINDI_WORDS

LANG_HINDI = "hindi"
LANG_HINGLISH = "hinglish"
LANG_ENGLISH = "english"
SUPPORTED_LANGUAGES = (LANG_HINDI, LANG_HINGLISH, LANG_ENGLISH)

# High-signal Roman Hindi / Hinglish words (deliberately excluding ambiguous English words like 'me', 'he', 'do', 'to', 'in', 'no')
_STRONG_HINGLISH_WORDS = {
    "hai", "hain", "nahi", "nhi", "kya", "kaise", "kaisa", "kaisi", "kab", "kahan", "kaha",
    "kyun", "kyu", "kyuki", "kyunki", "mujhe", "mujko", "mujhko", "mera", "meri", "mere",
    "tum", "tumhara", "tumhari", "tumhe", "aap", "aapka", "aapki", "aapko", "hum", "ham",
    "hamko", "humko", "hamara", "humara", "karo", "kro", "karna", "krna", "karke", "krke",
    "krka", "kar", "kiya", "kea", "bolo", "bolna", "bola", "batao", "bata", "batana",
    "samjhao", "samjha", "samajh", "samaj", "samjaya", "yaad", "yad", "dilana", "dila",
    "baje", "bje", "kal", "aaj", "parso", "subah", "shaam", "sham", "raat", "abhi", "baad",
    "pehle", "pahle", "bhai", "yaar", "dost", "theek", "thik", "haan", "achha", "accha",
    "achcha", "matlab", "matla", "hisaab", "hesab", "hamesha", "hamaja", "agar", "lekin",
    "phir", "fir", "bina", "khud", "wala", "wali", "wale", "kitna", "kitne", "chahiye",
    "hoga", "hogi", "honge", "gaya", "gayi", "gaye", "paya", "saka", "sakte", "sakta",
    "sakti", "esme", "isme", "usme", "apna", "apni", "apne", "awaz", "awaaz", "raha",
    "rahi", "rahe", "rha", "rhi", "hoon", "tha", "thi", "mein", "bhi", "kuch", "sab",
    "yeh", "woh", "kaise", "saade", "paune", "sava", "aadha", "dedh", "dhai", "ghanta",
    "ghante", "rakho", "rakhna", "rahaka", "chalu", "band", "kholo", "bhej", "bhejna",
    "namaste", "shukriya", "dhanyawad", "zaroor", "bilkul", "sirf", "bahut", "bohot",
    "thoda", "zyada", "jyada", "waqt", "samay", "kaam", "paisa", "paani", "khana",
}
_COMMON_ENGLISH_EXCLUSIONS = {
    "you", "the", "and", "for", "are", "not", "all", "one", "two", "can", "get", "set",
    "run", "see", "say", "use", "way", "day", "new", "now", "old", "own", "too", "big",
    "top", "hot", "but", "out", "off", "end", "put", "let", "cut", "bit", "lot", "box",
    "job", "pay", "tax", "law", "war", "art", "arm", "leg", "ear", "eye", "red", "bed",
    "cup", "hat", "pen", "key", "map", "net", "web", "app", "tab", "win", "fix", "bug",
    "tag", "tip", "try", "ask", "add", "age", "air", "act", "aim", "aid", "man", "bus",
    "bar", "car", "mat", "log", "son", "sun", "par", "per", "office", "message", "messages",
    "whatsapp", "youtube", "google", "chrome", "laptop", "computer", "meeting", "project",
    "assignment", "download", "call", "email", "mail", "file", "code", "phone", "class",
    "college", "time", "report", "please", "rahul",
}
_ROMAN_HINDI_EXTRA = {
    w.lower()
    for w in ROMAN_HINDI_WORDS.values()
    if w.isascii() and w.isalpha() and len(w) >= 3 and w.lower() not in _COMMON_ENGLISH_EXCLUSIONS
}
HINGLISH_VOCAB = _STRONG_HINGLISH_WORDS | _ROMAN_HINDI_EXTRA

_EXPLICIT_SWITCH_PATTERNS = (
    (LANG_HINDI, re.compile(r"(?i)\b(?:hindi\s+(?:me|mein|m)\s+(?:baat|bat|bolo|bolna|reply|jawab|likho)|speak\s+in\s+hindi|talk\s+(?:to\s+me\s+)?in\s+hindi|हिंदी\s+में\s+(?:बात|बोलो|जवाब))")),
    (LANG_HINGLISH, re.compile(r"(?i)\b(?:hinglish\s+(?:me|mein|m)\s+(?:baat|bat|bolo|bolna|reply|jawab|likho)|speak\s+in\s+hinglish|talk\s+(?:to\s+me\s+)?in\s+hinglish)")),
    (LANG_ENGLISH, re.compile(r"(?i)\b(?:english\s+(?:me|mein|m)\s+(?:baat|bat|bolo|bolna|reply|jawab|likho)|speak\s+in\s+english|talk\s+(?:to\s+me\s+)?in\s+english|reply\s+in\s+english|इंग्लिश\s+में\s+(?:बात|बोलो))")),
)


def detect_language(text: str, default: str = LANG_HINGLISH) -> str:
    """Classify user text into 'hindi' (Devanagari), 'hinglish' (Roman Hindi mix), or 'english'."""
    if not text or not text.strip():
        return default if default in SUPPORTED_LANGUAGES else LANG_HINGLISH

    devanagari_chars = len(re.findall(r"[\u0900-\u097F]", text))
    latin_chars = len(re.findall(r"[A-Za-z]", text))
    total_alpha = devanagari_chars + latin_chars
    if total_alpha == 0:
        return default if default in SUPPORTED_LANGUAGES else LANG_HINGLISH

    if devanagari_chars >= 2 and (devanagari_chars / total_alpha) >= 0.25:
        return LANG_HINDI

    tokens = re.findall(r"[a-zA-Z]+", text.lower())
    if not tokens:
        return default if default in SUPPORTED_LANGUAGES else LANG_HINGLISH

    neutral_words = {
        "ok", "okay", "k", "kk", "hmm", "hmmm", "hm", "oh", "ah", "wow",
        "nice", "cool", "great", "good", "fine", "thanks", "thank", "ty",
        "hi", "hello", "hey", "bye", "done", "sure", "alright",
    }
    if len(tokens) <= 2 and all(tok in neutral_words for tok in tokens):
        return default if default in SUPPORTED_LANGUAGES else LANG_HINGLISH

    hinglish_hits = sum(1 for tok in tokens if tok in HINGLISH_VOCAB)
    # Single strong Hinglish word in short utterances (<= 5 words), or >= 2 hits / >= 18% ratio
    if hinglish_hits >= 2 or (hinglish_hits == 1 and len(tokens) <= 5) or (hinglish_hits / len(tokens)) >= 0.18:
        return LANG_HINGLISH
    return LANG_ENGLISH


def detect_explicit_language_request(text: str) -> Optional[str]:
    """Detect if the user explicitly asked the AI to switch language."""
    if not text:
        return None
    for lang_code, pattern in _EXPLICIT_SWITCH_PATTERNS:
        if pattern.search(text):
            return lang_code
    return None


def map_settings_language(settings_language: str) -> Optional[str]:
    """Map AppSettings.language dropdown value to canonical language code, or None for Auto."""
    low = (settings_language or "").strip().lower()
    if low == "auto" or not low:
        return None
    if "hinglish" in low:
        return LANG_HINGLISH
    if "hindi" in low:
        return LANG_HINDI
    if "english" in low:
        return LANG_ENGLISH
    return None


def edge_tts_voice(lang_code: str) -> str:
    """Return the best Edge Neural TTS voice for the canonical language code."""
    if (lang_code or "").lower() in (LANG_HINDI, LANG_HINGLISH):
        return "hi-IN-SwaraNeural"
    return "en-IN-NeerjaNeural"


def prompt_instruction(lang_code: str, auto_mirror: bool = True) -> str:
    """Build language instruction for Gemini system prompt."""
    base = {
        LANG_HINDI: (
            "Reply clearly in natural conversational Hindi (Devanagari script). "
            "Keep technical terms and app names natural."
        ),
        LANG_ENGLISH: "Reply clearly in concise, friendly English (do not mix Hindi words).",
        LANG_HINGLISH: (
            "Reply naturally in friendly Hinglish (casual Hindi + English mix in Roman script "
            "unless the user writes in Devanagari)."
        ),
    }.get(lang_code, "Reply naturally in Hinglish, Hindi, or English matching the user.")

    if auto_mirror:
        return (
            "STRICT LANGUAGE MIRRORING RULE: Always mirror the exact language of the user's LATEST spoken or typed message "
            "and reply ONLY in that EXACT language. "
            "If the user speaks or writes in English -> reply 100% in natural English (do NOT mix Hindi words). "
            "If the user speaks or writes in Hindi -> reply in natural Hindi. "
            "If the user mixes Hindi and English (Hinglish) -> reply in friendly Hinglish. "
            "Ignore the language of older messages whenever the user switches language."
        )
    return base


class LanguageTracker:
    """Tracks live turn language and persists the user's preferred language in BrainDB."""

    PROFILE_KEY = "preferred_language"

    def __init__(self, db: Optional[BrainDB] = None, window_size: int = 5):
        self._db = db
        self._window: Deque[str] = collections.deque(maxlen=max(3, int(window_size)))
        self._last_turn_lang: Optional[str] = None
        self._preferred: str = LANG_HINGLISH
        if self._db is not None:
            saved = self._db.get_profile_fact(self.PROFILE_KEY)
            if saved in SUPPORTED_LANGUAGES:
                self._preferred = saved

    @property
    def preferred_language(self) -> str:
        return self._preferred

    @property
    def last_turn_language(self) -> Optional[str]:
        return self._last_turn_lang

    def observe(self, user_text: str) -> str:
        """Detect turn language, handle explicit switch requests, and persist stable preference."""
        explicit = detect_explicit_language_request(user_text)
        if explicit is not None:
            self._last_turn_lang = explicit
            self._preferred = explicit
            self._window.clear()
            self._window.extend([explicit] * 3)
            if self._db is not None:
                self._db.set_profile_fact(self.PROFILE_KEY, explicit, confidence=1.0, source="explicit")
            return explicit

        detected = detect_language(user_text, default=self._preferred)
        self._last_turn_lang = detected
        self._window.append(detected)

        # Update persistent preference when a language holds majority in recent turns
        counts = collections.Counter(self._window)
        top_lang, top_count = counts.most_common(1)[0]
        if top_lang != self._preferred and (len(self._window) == 1 or top_count >= 2):
            self._preferred = top_lang
            if self._db is not None:
                self._db.set_profile_fact(self.PROFILE_KEY, top_lang, confidence=0.85, source="auto_detected")
        elif self._db is not None and self._db.get_profile_fact(self.PROFILE_KEY) is None:
            self._db.set_profile_fact(self.PROFILE_KEY, self._preferred, confidence=0.8, source="auto_detected")

        return detected

    def effective_language(self, settings_language: str = "Auto", use_last_turn: bool = True) -> str:
        """Resolve which language to speak/reply in right now."""
        forced = map_settings_language(settings_language)
        if forced is not None:
            return forced
        if use_last_turn and self._last_turn_lang in SUPPORTED_LANGUAGES:
            return self._last_turn_lang
        return self._preferred
