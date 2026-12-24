"""Minute-precision reminders in the PC's local calendar."""
import calendar
from datetime import datetime, timedelta
import json
import re

from src.hinglish import number, clock, DIGITS

MONTHS = {}
for i, group in enumerate((
    "january jan जनवरी", "february feb फरवरी फ़रवरी", "march mar मार्च", "april apr अप्रैल",
    "may मई", "june jun जून", "july jul जुलाई", "august aug अगस्त", "september sep sept सितंबर सितम्बर",
    "october oct अक्टूबर", "november nov नवंबर नवम्बर", "december dec दिसंबर दिसम्बर"),1):
    MONTHS.update(dict.fromkeys(group.split(),i))
DAYS = {}
for i,group in enumerate(("monday mon somvar somwar सोमवार","tuesday tue mangalwar मंगलवार",
    "wednesday wed budhwar बुधवार","thursday thu guruwar गुरुवार","friday fri shukrawar शुक्रवार",
    "saturday sat shanivar शनिवार","sunday sun ravivar रविवार")):
    DAYS.update(dict.fromkeys(group.split(),i))
DATES = {}
for i,group in enumerate(("ikkis ikkees इक्कीस","bais baais बाईस","teis तेईस","chaubis chaubees चौबीस",
                          "pachis पच्चीस","chabbis छब्बीस","sattais सत्ताईस","atthais अट्ठाईस",
                          "untis untees उनतीस","tees तीस","iktis ikattis इकतीस"),21):
    DATES.update(dict.fromkeys(group.split(),str(i)))
MONTH = "|".join(MONTHS)
DAY = "|".join(DAYS)
DATE_ERROR = ("hint","Date ya time check karein. Example: 15 August 2030 subah 6 baje meeting yaad dilana.")
TAG = re.compile(r"^\[(daily|weekly|monthly|yearly)\] (.+)$")
TIME = re.compile(r"(?:(subah|shaam|sham|raat|dopahar|morning|evening|night) )?([^ :]+?)(?::(\d{2}))? *(am|pm)?(?: baje| bje)?(?= |$)",re.I)


def normalize(t):
    t = t.translate(DIGITS)
    t = re.sub(r"\b([ap])\.? ?m\.?(?= |$)",r"\1m",t,flags=re.I)
    return re.sub(r"(?<!\S)(?:tarikh|tareekh|tarik|tariq|tareek|tarek|tarikhe|तारीख|तारीख़|तारीक)(?= |$)","tarikh",t,flags=re.I)


def read_time(t):
    t = clock(normalize(t.lower().strip()))
    t = re.sub(r"^(\S+) (?:baje|bje) (subah|shaam|raat|sham|dopahar|am|pm)(?= |$)",r"\2 \1 baje",t)
    t = re.sub(r"^(am|pm) (\S+) baje",r"\2 \1",t)
    m = TIME.match(t)
    if not m or not number(m[2]).isdecimal() or len(number(m[2]))>2:
        return None
    h,minute = int(number(m[2])),int(m[3] or 0)
    period = m[4] or m[1]
    if h>23 or minute>59 or (period and not 1<=h<=12):
        raise ValueError()
    if period:
        pm = period in ("pm","shaam","sham","raat","dopahar","evening","night")
        if period in ("raat","night") and h==12:
            pm=False
        h=h%12+12*pm
    rest = re.sub(r"^(?:ko|pe|par|me|mein|to|को|पर|में) +","",t[m.end():].strip())
    if re.match(r"^se \d+ (?:baje|bje)",rest):
        raise ValueError()
    return h,minute,not period and 1<=h<=12 and not m[3],rest


def following(stamp, repeat, now):
    """Advance past missed occurrences without drifting the day of month."""
    if stamp>now:
        return stamp
    if repeat in ("daily","weekly"):
        step=timedelta(days=1 if repeat=="daily" else 7)
        return stamp+step*((now-stamp)//step+1)
    if repeat in ("monthly","yearly"):
        for offset in range(10):
            y,m = (now.year+offset,stamp.month) if repeat=="yearly" else divmod(now.year*12+now.month-1+offset,12)
            if repeat=="monthly":
                m+=1
            if y>9999:
                return None
            if stamp.day<=calendar.monthrange(y,m)[1]:
                candidate=stamp.replace(year=y,month=m)
                if candidate>now:
                    return candidate


def resolve(info, now):
    if "hour" not in info:
        return "ask_time", json.dumps(info)
    if info.get("ambiguous"):
        return "ask_period", json.dumps(info)
    if not info.get("message"):
        return "ask_message", json.dumps(info)
    stamp=now.replace(hour=info["hour"],minute=info["minute"],second=0,microsecond=0)
    repeat=info.get("repeat","")
    try:
        if "weekday" in info:
            stamp+=timedelta(days=(info["weekday"]-stamp.weekday())%7)
            stamp=following(stamp,"weekly",now)
        elif "date" in info:
            stamp=datetime.fromisoformat(info["date"]).replace(hour=stamp.hour,minute=stamp.minute)
        elif "day" in info:
            day=info["day"]
            if "year" in info:
                stamp=stamp.replace(year=info["year"],month=info["month"],day=day)
            elif "month" in info:
                stamp=following(stamp.replace(year=2000,month=info["month"],day=day),"yearly",now)
            else:
                stamp=following(stamp.replace(year=2000,month=1,day=day),"monthly",now)
        elif stamp<=now:
            stamp+=timedelta(days=1)
        if not stamp or stamp<=now:
            return "hint","Ye time nikal gaya. Future date aur time batayein."
    except (ValueError,OverflowError):
        return DATE_ERROR
    tag=f"[{repeat}] " if repeat else ""
    return "remind", f"{stamp:%Y-%m-%d %H:%M} "+tag+info["message"]


def answer(kind,payload,text,now):
    info=json.loads(payload)
    t=text.strip(" .,!?।").lower()
    if kind=="ask_time":
        try:
            result=read_time(t)
        except ValueError:
            return DATE_ERROR
        if not result:
            return None
        h,m,amb,rest=result
        if rest and rest not in ("ko","pe","par","mein","me","को"):
            return None
        info.update(hour=h,minute=m,ambiguous=amb)
    elif kind=="ask_period":
        if t not in ("subah","shaam","sham","am","pm","raat"):
            return None
        info.update(hour=info["hour"]%12+(0 if t in ("subah","am") else 12),ambiguous=False)
    elif kind=="ask_message" and t.startswith("message "):
        info["message"]=text[8:].strip()
    else:
        return None
    return resolve(info,now)


def parse(t, raw, now):
    t=normalize(t)
    if re.fullmatch(r"(kal|aaj|tomorrow|today)(?: ke| ke mere)?(?: saare| sare| sabhi)? reminders?(?: batao| dikhao| list)?",t):
        return "day_list", "1" if t.startswith(("kal","tomorrow")) else "0"
    if t in ("mere reminders batao","saare reminders batao","reminders batao"):
        return "reminders",""
    m=re.fullmatch(r"(\d{1,4}) (?:min|minutes?|mins) baad (?:phir|fir|dobara|dubara) ya+d dilana|snooze (\d{1,4})(?: minutes?| min)?",t)
    if m:
        return ("snooze",m[1] or m[2]) if int(m[1] or m[2]) else DATE_ERROR
    m=re.fullmatch(r"(.+?)(?: wala| wali)? reminder (?:cancel|delete|remove)(?: karo| kar do)?|cancel (.+?) reminder",t)
    if m:
        return "cancel_reminder",m[1] or m[2]
    m=re.fullmatch(r"(.+?)(?: wala)?(?: reminder)? (?:(\d{1,2})(?: baje)? ki jagah |ko |ka time )(.+?) (?:kar do|karo|shift karo|set karo)",t)
    if not m:
        m=re.fullmatch(r"(.+?)(?: wala)? reminder (?:(\d{1,2}) se )?(.+?) (?:kar do|karo|shift karo|set karo)",t)
    if m and (m[2] or "reminder" in t):
        try:
            tm=read_time(m[3])
        except ValueError:
            return DATE_ERROR
        if tm and not tm[3]:
            return "move_reminder",json.dumps([m[1],m[2],*tm[:3]])
    suffix=r" (?:ya+d (?:dilana|delana|dila dena|dila do|dilao|dila de)|(?:ki )?reminder (?:lagao|laga do)|batana|बताना|bolna)$"
    if not re.search(suffix,t) and not t.startswith("remind me "):
        return None
    body=re.sub(suffix,"",t)
    body=re.sub(r"^(?:mujhe |mujko |remind me (?:on )?)","",body)
    if re.match(r"(?:in )?\S+ (?:minutes?|mins?|hours?|ghanta|ghante)\b",body):
        return None
    info={}
    for pattern,kind in [(r"har mahine(?: ki)?|monthly|हर महीने की|हर महीने","monthly"),
                         (r"har saal|yearly|annually|हर साल","yearly"),
                         (r"har hafte|weekly|हर हफ्ते","weekly"),
                         (r"roz|roj|har din|daily","daily")]:
        m=re.match("(?:"+pattern+") ",body)
        if m:
            info["repeat"]=kind
            body=body[m.end():]
            break
    body=re.sub(rf"^({MONTH}) (\d{{1,2}})(?:st|nd|rd|th)?(?= |,|$)",r"\2 \1",body)
    body=re.sub(r"^(\d{1,2})(?:st|nd|rd|th) ",r"\1 ",body)
    m=re.match(rf"(?:(har|every|हर) )?({DAY})(?= |$)",body)
    if m:
        info["weekday"]=DAYS[m[2]]
        if m[1]:
            info["repeat"]="weekly"
    else:
        m=re.match(r"(aaj|ajj|today|kal|tomorrow|parso|parson|परसों)(?= |$)",body)
        if m:
            delta=0 if m[1] in ("aaj","ajj","today") else 1 if m[1] in ("kal","tomorrow") else 2
            info["date"]=(now.date()+timedelta(days=delta)).isoformat()
        else:
            m=re.match(r"(\d{4})-(\d{1,2})-(\d{1,2})(?= |$)|(\d{1,2})[/-](\d{1,2})[/-](\d{4})(?= |$)",body)
            if m:
                info.update(year=int(m[1] or m[6]),month=int(m[2] or m[5]),day=int(m[3] or m[4]))
            else:
                m=re.match(rf"(\S+?) (tarikh|{MONTH})(?:,? (\d{{4}}))?(?= |$)",body)
                if m:
                    value=DATES.get(m[1],number(m[1]))
                    if not value.isdecimal() or len(value)>2 or m[2]=="tarikh" and m[3]:
                        return DATE_ERROR
                    info["day"]=int(value)
                    if m[2]!="tarikh":
                        info["month"]=MONTHS[m[2]]
                    if m[3]:
                        info["year"]=int(m[3])
    if m:
        body=re.sub(r"^(?:(?:ko|को|at|ki|की) )+","",body[m.end():].strip())
        if body in ("ko","को"):
            body=""
    if not body and not info:
        return DATE_ERROR
    if not info:
        if re.fullmatch(r"[^0-9]+",body) and re.search(r"ya+d dilana$",t) and not re.match(r"^(?:subah|shaam|raat|dopahar|saade|sawa|paune) ",body) and not number(body.split()[0]).isdecimal() and "baje" not in body:
            return "ask_time",json.dumps({"message":body})
        if not re.match(r"(?:at )?(?:\d{1,2}(?::\d{2})? *(?:am|pm)|subah |shaam |raat )",body):
            return None
    if info.get("repeat")=="monthly" and "day" not in info:
        return DATE_ERROR
    try:
        tm=read_time(body.removeprefix("at "))
    except ValueError:
        return DATE_ERROR
    if tm:
        h,minute,amb,rest=tm
        info.update(hour=h,minute=minute,ambiguous=amb)
    else:
        if re.match(r"\d+[:/-]",body):
            return DATE_ERROR
        rest=body
    if not tm and t.endswith((" batana"," बताना")) and "day" not in info:
        return None
    rest=re.sub(r"^(?:mujhe|mujko) ","",rest)
    rest=re.sub(r" (?:ki|की)$","",rest)
    if rest in ("ko","को","me","mein"):
        rest=""
    if not info.get("repeat") and "month" in info and re.search(r"\b(?:birthday|anniversary)\b|जन्मदिन|सालगिरह",rest):
        info["repeat"]="yearly"
    if re.search(r"\b(?:am|pm|subah|shaam|raat)\b",rest):
        return DATE_ERROR
    original=re.sub(suffix,"",raw,flags=re.I)
    original=re.sub(r" (?:याद दिलाना|याद दिलाओ|याद दिला देना|याद दिला दो|याद दिला दे)$","",original)
    original=re.sub(r" (?:ki|की)$","",original,flags=re.I)
    info["message"]=" ".join(original.split()[-len(rest.split()):]) if rest else ""
    return resolve(info,now)


def entries(lines):
    from src.companion import reminder
    for line in lines.splitlines():
        try:
            stamp,msg=reminder(line)
        except ValueError:
            continue
        match=TAG.fullmatch(msg)
        yield line,stamp,match[1] if match else "",match[2] if match else msg


def agenda(lines, day):
    result=[]
    for line,stamp,repeat,msg in entries(lines):
        candidate=following(stamp,repeat,day.replace(hour=0,minute=0,second=0,microsecond=0)-timedelta(seconds=1))
        if candidate and candidate.date()==day.date():
            result.append(f"{candidate:%H:%M} {msg}")
    return sorted(result)


def edit(lines,action,arg,now):
    if action=="move_reminder":
        query,old,hour,minute,ambiguous=json.loads(arg)
    else:
        query=arg
    matches=[e for e in entries(lines) if re.search(r"(?<!\w)"+re.escape(query)+r"(?!\w)",e[3],re.I)]
    if action=="move_reminder" and old:
        matches=[e for e in matches if (e[1].hour%12==int(old)%12 if 1<=int(old)<=12 else e[1].hour==int(old))]
    if len(matches)!=1:
        return lines,"No unique reminder. Check /reminders and use the full name."
    line,stamp,repeat,msg=matches[0]
    rows=lines.splitlines()
    idx=rows.index(line)
    if action=="cancel_reminder":
        rows.pop(idx)
        return "\n".join(rows),"Reminder cancelled: "+msg
    if ambiguous:
        hour=hour%12+12*(stamp.hour>=12)
    updated=stamp.replace(hour=hour,minute=minute)
    if updated<=now:
        return lines,"Ye time nikal gaya. Future time batayein."
    rows[idx]=f"{updated:%Y-%m-%d %H:%M}"+line[16:]
    return "\n".join(rows),"Reminder updated: "+rows[idx]


def announce(line,now):
    _,stamp,repeat,msg=next(entries(line))
    label="Missed reminder" if now-stamp>=timedelta(minutes=1) else "Reminder"
    return f"{label}. {msg}."


def confirmation(line):
    _,stamp,repeat,msg=next(entries(line))
    return f"Reminder saved. {repeat} {stamp:%d %B %Y, %I:%M %p}. {msg}."


class Speaker:
    """Windows SAPI reads plain text locally. All COM calls stay on the Qt thread."""
    def __init__(self):
        self.voice=None
        self.default_voice=None

    def speak(self,text):
        import sys
        if sys.platform!="win32":
            return False
        try:
            if self.voice is None:
                from win32com.client import Dispatch
                self.voice=Dispatch("SAPI.SpVoice")
                self.default_voice=self.voice.Voice
            try:
                token=self.default_voice
                if re.search("[ऀ-ॿ]",text):
                    voices=self.voice.GetVoices("Language=439")
                    if voices.Count:
                        token=voices.Item(0)
                self.voice.Voice=token
            except Exception:
                pass  # Some Windows voices do not expose a language token.
            # SVSFlagsAsync | SVSFIsNotXML
            self.voice.Speak(text,17)
            return True
        except Exception:
            self.voice=self.default_voice=None
            return False

    def stop(self):
        if self.voice is not None:
            try:
                self.voice.Speak("",19)
            except Exception:
                pass
            self.voice=None
