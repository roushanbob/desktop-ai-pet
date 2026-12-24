"""Small, deterministic daily commands shared by chat and voice."""
from datetime import datetime, timedelta
import re

HELP = "Try ‘10 min baad pani yaad dilana’ ya ‘kal subah 8 baje call yaad dilana’."
from src import smart_reminders as smart
from src.hinglish import number, duration, clock

ALIASES = {
    "याद दिला दो":"yaad dilana", "याद दिला दे":"yaad dilana",
    "रिमाइंडर":"reminder","कैंसल करो":"cancel karo","वाला":"wala","बताओ":"batao",
    "एएम":"am","पीएम":"pm","सारे":"saare","के":"ke",
    "रुकना":"rukna","रुको":"ruko","मुझे":"mujhe","घंटा":"ghanta","सेकंड":"seconds",
    "रात":"raat","दोपहर":"dopahar","रोज़":"roz","लगा दो":"laga do",
    "याद दिलाना":"yaad dilana", "याद दिलाओ":"yaad dilana", "याद दिला देना":"yaad dilana",
    "मिनट":"minute", "घंटे":"hours", "बाद":"baad", "बजे":"baje", "सुबह":"subah",
    "शाम":"shaam", "कल":"kal", "आज":"aaj", "रोज":"roz", "हर दिन":"har din",
    "नोट कर लो":"note kar lo", "नोट करो":"note karo", "नोट्स दिखाओ":"notes dikhao",
    "टास्क दिखाओ":"tasks dikhao", "टाइमर":"timer", "लगाओ":"lagao", "का":"ka",
}
def speech_text(text):
    if text.isascii():
        return text
    for word, replacement in ALIASES.items():
        text = re.sub(r"(?<!\S)" + word + r"(?!\S)", replacement, text)
    return text

def parse(text, now=None):
    now = now or datetime.now()
    raw = " ".join(text.split()).strip(" .,।!")
    if re.match(r"^(?:type|likho|dictate|टाइप|लिखो)\s",raw,re.I):
        return None
    if not raw or raw.startswith(("/remember ", "/forget ", "/memory ", "/type ")):
        return None
    raw = re.sub(r"^(?:(?:bhai|please|plz|yaar|zara|hey)[ ,]+)+", "", raw, flags=re.I)
    t = speech_text(raw).rstrip("?").strip().lower()
    t = re.sub(r"^(?:भाई|यार|प्लीज)[ ,]+|[ ,]+(?:भाई|यार|please|bhai)$","",t) if not t.startswith(("note ","add task ","/note ")) else t
    if re.fullmatch(r"(?:aaj (?:kya (?:kya )?karna hai|ke kaam|kitne kaam baaki hain)|(?:mere |meri |pending |show )?(?:tasks?|kaam)(?: dikha[o]?| batao| list)|show tasks|daily plan|/today)", t):
        return "today", ""
    if t in ("notes dikha", "notes dikhao", "mere notes dikha", "mere notes dikhao","show notes","/notes"):
        return "notes", ""
    if t in ("reminders dikhao","show reminders","/reminders"):
        return "reminders", ""
    if t in ("bas", "chup ho ja", "stop speaking", "बस", "चुप हो जा"):
        return "quiet", ""
    if t in ("timer me kitna time bacha hai", "timer status", "timer mein kitna time bacha hai"):
        return "timer", "status"
    if raw.endswith("?") and not t.startswith(("/note ", "note kar ", "note karo ", "add note ")):
        return None
    if t in ("last note delete kar", "last note delete karo", "delete last note"):
        return "delnote", "last"
    m = re.fullmatch(r"(?:/delnote|delete note|note delete karo) (\d{1,2})", t)
    if m:
        return "delnote", m[1]
    m = re.fullmatch(r"(?:/note|note (?:kar le|kr le|kar lo|karo|kr|kar|this)|नोट करो|नोट कर लो|add note|save note)[ :,]+(.+)", raw, re.I)
    if m:
        return "note", m[1]
    if t in ("/note", "note kar le", "note karo", "add note", "save note"):
        return "hint", "Try ‘Note kar le milk lana’."
    if raw.endswith("?"):
        return None
    m = re.fullmatch(r"(?:add task|task add(?: karo| kr)?|task (?:likho|banao)|task me(?:in)? add karo|टास्क जोड़ो|टास्क ऐड करो)[ :,]+(.+)|(.+?)(?:,? task me(?:in)?|,) add (?:kar de|kr de|karo)", raw, re.I)
    if m and not re.search(r"\b(mat|nahi|don't|never|how|kaise)\b", t):
        return "task", m[1] or m[2]
    m = re.fullmatch(r"(?:mera )?(?:task (\d{1,2})|(?:pehla|first) task) (?:done|complete|ho gaya|complete ho gaya)", t)
    if m:
        return "done", m[1] or "1"
    m = re.fullmatch(r"(?:timer (pause|resume|cancel|stop|status|band)(?: karo| kar do| kr)?|(pause|resume|cancel|stop) timer|timer me(?:in)? kitna (?:time|samay) (?:bacha|baaki)(?: hai)?|/timer)", t)
    if m:
        return "timer", m[1] or m[2] or "status"
    t = duration(t)
    t = re.sub(r"^(\S+) (minutes?|mins?) (?:rukna|ruko)$", r"\1 \2 timer", t)
    m = re.fullmatch(r"(\S+) (minutes?|mins?|seconds?|sec|ghante?|ghanta|hours?)(?: ka)? timer(?: laga do| lagao| laga de)?", t)
    if m and number(m[1]).isdecimal() and len(number(m[1])) <= 5:
        secs = int(number(m[1])) * (60 if m[2][0]=="m" else 1 if m[2][0]=="s" else 3600)
        return "starttimer", str(secs)
    if t in ("snooze", "/snooze", "10 min baad phir yaad dilana", "10 minute baad phir yaad dilana"):
        return "snooze", ""
    if re.search(r"\b(?:mat|na|nahi|nhi|don't|never|how|kaise|kese|agar|if)\b|(?<!\S)(?:मत|नहीं|नही|ना)(?= |$)", t):
        return None
    middle = re.fullmatch(r"(.+?) (?:ya+d (?:dilana|dila dena|dila do)|याद दिलाना|याद दिला देना|batana|बताना) (?:ki|की|कि|that) (.+)",raw,re.I)
    if middle:
        raw=middle[1]+" "+middle[2]+" yaad dilana"
        t=speech_text(raw).lower()
    special = smart.parse(t,raw,now)
    if special:
        if special[0]=="ask_period" and re.match(r"^(?:kal|aaj|tomorrow|today|roz|har din) \S+ (?:baje|bje) ",t):
            return "period",raw
        return special
    suffix = r"(?:ya+d (?:dilana|dila dena|dila do|dilao|dila de)|(?:ko )?bolna|reminder (?:lagao|laga do))"
    if not re.search(r" " + suffix + "$", t) and not t.startswith("remind me "):
        return None
    # Keep the original message intact even when speech uses Devanagari.
    body = re.sub(" " + suffix + "$", "", t)
    body = re.sub(r"^(?:mujhe |mujko |remind me (?:in )?)", "", body)
    body = duration(body)
    m = re.fullmatch(r"(\S+) (mins?|minutes?|hours?|ghante|ghanta)(?: baad| bad)?(?: to)?(?: (.+))?", body)
    repeat = False
    if m:
        value = number(m[1])
        if not value.isdecimal() or len(value)>5 or not int(value):
            return "hint", HELP
        stamp = now + timedelta(minutes=int(value)*(1 if m[2].startswith("m") else 60))
        if stamp.second or stamp.microsecond:
            stamp += timedelta(minutes=1)
        message = m[3]
    else:
        timed = clock(body)
        m = re.fullmatch(r"(kal|aaj|roz|roj|har din|daily|tomorrow|today)?\s*(?:at )?(subah|shaam|sham|raat|dopahar)?\s*([^ :]+)(?::(\d\d))? *(am|pm)?(?: baje| bje)?(?: to)?(?: (.+))?",timed)
        if not m or not number(m[3]).isdecimal() or len(number(m[3]))>2:
            return "hint", HELP
        hour, minute = int(number(m[3])), int(m[4] or 0)
        period = m[5] or m[2]
        if hour>23 or minute>59 or (period and not 1<=hour<=12):
            return "hint", HELP
        if not period and 1<=hour<=12 and (not m[4] or timed!=body):
            return "period", raw
        if period:
            hour = hour%12 + (12 if period in ("pm","shaam","sham","raat","dopahar") else 0)
        stamp = now.replace(hour=hour, minute=minute, second=0, microsecond=0)
        repeat = m[1] in ("roz","roj","har din","daily")
        if m[1] in ("kal","tomorrow") or (stamp<=now and m[1] not in ("aaj","today")):
            stamp += timedelta(days=1)
        message = m[6]
    if not message:
        return "missing", raw
    if re.search(r"\b(?:am|pm|subah|shaam|raat)\b", message):
        return "hint", HELP
    if stamp<=now:
        return "hint", "Ye time nikal gaya. " + HELP
    raw = re.sub(r"[ ,]+(?:भाई|यार|please|bhai)$","",raw,flags=re.I)
    original = re.sub(r" (?:याद दिलाना|याद दिलाओ|याद दिला देना|"+suffix+r")$", "", raw, flags=re.I)
    message = " ".join(original.split()[-len(message.split()):])
    message = re.sub(r" (?:ki|की)$", "", message, flags=re.I)
    return "remind", f"{stamp:%Y-%m-%d %H:%M} " + ("[daily] " if repeat else "") + message


def with_period(original, period):
    text = speech_text(original)
    prefix = re.match(r"(?:(?:mujhe|mujko|remind me|kal|aaj|roz|roj|har din|daily|tomorrow|today|at) )*", text, re.I)
    return parse(prefix[0] + period + " " + text[prefix.end():]) or ("hint", HELP)


def with_message(original, message):
    text = speech_text(original)
    suffix = re.search(r" (?:ya+d .+|bolna|reminder .+)$", text, re.I)
    if suffix:
        text = text[:suffix.start()] + " " + message + suffix[0]
    else:
        text += " " + message
    return parse(text) or ("hint", HELP)
