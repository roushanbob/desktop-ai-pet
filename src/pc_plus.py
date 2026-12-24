"""Extra local commands. No generated scripts or arbitrary input to the shell."""
import os
import re
import time
import shutil
import subprocess
from pathlib import Path

def blocked(text):
    t = text.casefold().replace("’", "'")
    if re.search(r"(?:^|\s)(?:ना|न|नही|नहीं|मत|क्या|क्यों|कैसे)(?:\s|$)",t) and not t.endswith(("खोल ना","चला ना")):
        return True
    if re.search(r"\b(?:na khol|na kar|na chala|na kholo|nako|na karo)\b",t):
        return True
    # Do not turn a question, diagnosis or quoted instruction into an action.
    if re.fullmatch(r"(?:clipboard (?:me|mein) kya hai|what(?:'s| is) in (?:my )?clipboard)[?.!]*", t.strip()):
        return False
    if re.search(r"\b(?:matlab|meaning|shortcut|samjha|samjhana|bataiye|batao kaise|kaise|kes[eai]|kya hoga|kya hua tha|kyu|problem|issue|kharab|error|broken|stuck|failed|failing|wrong|working|trouble|help|fix|means|does|did|can you explain|should|ho gaya|ho gayi|ho raha|ho rahi|band hai|off hai|on hai|chalu hai|nhi|nai|nahin|without|stop saying)\b|मत |क्या होगा|कैसे|क्यों|खराब|नहीं|समझाओ",t):
        return True
    if re.fullmatch(r"is (?:window|tab)(?: ko)? (?:band|minimize|maximize) (?:karo|kar do)", t.strip()):
        return False
    if re.search(r"[?？]|\b(?:kya|what|when|batao|hai|hain|was|is|are|if)\b|क्या",t):
        if not re.search(r"\b(?:time|date|battery|cpu|ram|clipboard|baja|samay|khula|timer|aankhon|mood)\b",t):
            return True
    return bool(re.search(
        r"\b(?:mat|nahi+n?|nhi|naheen|mt|dont|don't|never|not|no|without|kaise|kese|kyun|kyu|how|why|explain|samjhao|agar|if|instead|avoid|should|would|could i|can i)\b"
        r"|मत(?:\s|$)|नहीं|नही|कैसे|क्यों|क्या करना|kya (?:hota|kar)|(?<!mein )kya hai|\b(?:what|when) (?:is|does|happens)\b(?!.*\b(?:time|date|battery|cpu|ram)\b)", t))

def normalize(text):
    t = re.sub(r"^(?:(?:hey|bhai|please|plz|zara|yaar|jarvis|mere liye|abhi)[ ,]+)+", "", text.strip(), flags=re.I)
    t = re.sub(r"\bsaamne\b","samne", t, flags=re.I)
    t = re.sub(r"\s+(?:please|bhai|yaar)$", "", t, flags=re.I)
    t = re.sub(r"\b(?:khol do|khol de|kholna|kholo na|open kar do)\b", "kholo", t, flags=re.I)
    app = re.fullmatch(r"(?:(?:open|kholo|start) )?((?:google )?chrome|crom|chorme|crome|krom|notpad|notepad|calculater|calculator|vs code|youtube|you tube|yutube)(?: (?:open(?: kar| kr| karo)?|kholo|khol|khol do|chala de|chala do|start karo))?[.!]?", t, re.I)
    if app and t.rstrip(".!").casefold() != app[1].casefold():
        name = app[1].lower()
        return "open " + {"crom":"chrome","crome":"chrome","chorme":"chrome","krom":"chrome",
                          "notpad":"notepad","calculater":"calculator","you tube":"youtube","yutube":"youtube"}.get(name,name)
    vol = re.fullmatch(r"(?:awaj|aawaz|awaz|awaaz|awas|volume|sound) (?:thodi |thoda |tori )?(kam|badha|bada|tez)(?: kar| kr| karo| kar do| do| de)?[.!]?", t, re.I)
    if vol:
        return "volume down" if vol[1].lower()=="kam" else "volume up"
    return re.sub(r"\b(?:kar do|kr do|krdo|kardo|kr)\b", "karo", t, flags=re.I)

def extra(raw):
    from src.pc_control import PCAction, SITE_ALIASES
    t = raw.lower().strip(" .!?")
    if t in ("unmute", "unmute karo", "awaaz wapas lao", "sound on"):
        return PCAction("volume", "unmute", "Unmute")
    match = re.fullmatch(r"(?:set )?/?(?:vol(?:ume)?|awaaz|awaz|sound)(?: ko| to)?\s*(\d{1,3})\s*(?:%|percent|per cent)?(?: pe| par)?(?: set)?(?: karo| rakho)?", t)
    if match and int(match[1]) <= 100:
        return PCAction("volume", str(int(match[1])), f"Volume {match[1]}%")
    match = re.fullmatch(r"chrome (?:mein|me|par|pe) (\w+) (?:kholo|open karo)", t)
    if match and match[1] in SITE_ALIASES:
        name,url = SITE_ALIASES[match[1]]
        return PCAction("open_url", url, "Open " + name)
    if t in ("awaaz dheemi karo","awaz dheemi karo","thoda volume kam karo","volume ghata do"):
        return PCAction("volume","down","Lower volume")
    if t in ("buttons dikhao","list buttons","show buttons","scan buttons"):
        return PCAction("buttons","","List visible buttons")
    match = re.fullmatch(r"click (?:button )?(.{1,80})|(.{1,80}) (?:button )?(?:pe |par )?click karo", t)
    if match and t not in ("click karo","click here","click mouse"):
        name = match[1] or match[2]
        return PCAction("button",name,"Click button " + name,True)
    if t in ("click","mouse click","click karo","click here","click mouse","right click","double click"):
        return PCAction("mouse", t if t in ("right click","double click") else "click",t,True)
    match = re.fullmatch(r"(?:move (?:mouse|cursor)(?: to)?|mouse|cursor) (\d{1,5})[ ,]+(\d{1,5})(?: par le jao)?", t)
    if match:
        return PCAction("mouse","move "+match[1]+" "+match[2],t)
    match = re.fullmatch(r"scroll (down|up|neeche|upar)(?: (\d{1,2}))?(?: karo)?", t)
    if match:
        steps = max(1,min(20,int(match[2] or 3)))
        return PCAction("mouse","scroll "+str(steps if match[1] in ("up","upar") else -steps),t)
    match = re.fullmatch(r"(copy|move|rename|create folder) (.+?) (?:to|in) (.+?)",raw.strip(),re.I)
    if match:
        op,src,dst = match.groups()
        if "|" not in raw:
            return PCAction("manage_file","|".join((op.lower(),src,dst)),raw,True)
    return None

FOLDERS = {s.lower():s for s in ("Downloads","Documents","Desktop","Pictures","Music","Videos")}
def local_path(spec,home):
    parts = spec.replace("\\","/").split("/")
    if len(parts)>2 or parts[0].lower() not in FOLDERS:
        raise ValueError("Use a personal folder, for example Downloads/report.pdf")
    root = home / FOLDERS[parts[0].lower()]
    if not root.is_dir() or root.is_symlink() or getattr(root,"is_junction",lambda:False)():
        raise ValueError("Choose an existing local folder")
    return root if len(parts)==1 else child(root,parts[1])

def child(root,name):
    if not re.fullmatch(r"[\w][\w .()-]{0,119}",name) or name.endswith((" ",".")) or re.match(r"^(con|prn|aux|nul|com\d|lpt\d)(\.|$)",name,re.I):
        raise ValueError("Use a simple file or folder name")
    p = root/name
    if p.is_symlink() or getattr(p,"is_junction",lambda:False)():
        raise ValueError("Links are excluded")
    return p

def manage(spec,home=None):
    home = home or Path.home()
    op,src,dst = spec.split("|")
    if op=="create folder":
        parent = local_path(dst,home)
        target = child(parent,src)
        target.mkdir()
        return target.is_dir(),f"Created {target}"
    source = local_path(src,home)
    if not source.is_file() or source.suffix.lower() not in ".pdf .txt .csv .docx .xlsx .pptx .png .jpg .jpeg .mp3 .mp4 .md .webp".split():
        raise ValueError("Choose an existing document, picture or media file")
    target = child(source.parent,dst) if op=="rename" else child(local_path(dst,home),source.name)
    if target.exists() or target.suffix.lower()!=source.suffix.lower():
        raise ValueError("Destination exists or file extension changed")
    size = source.stat().st_size
    if op=="copy":
        with source.open("rb") as inp,target.open("xb") as out:
            shutil.copyfileobj(inp,out)
    elif op in ("move","rename"):
        source.rename(target)  # Windows refuses to replace an existing destination
    else:
        raise ValueError("Unsupported operation")
    ok = target.is_file() and target.stat().st_size==size and (op=="copy" or not source.exists())
    return ok, f"{op} verified: {target}" if ok else "File change could not be verified"

def audio(mode):
    from pycaw.pycaw import AudioUtilities
    end = AudioUtilities.GetSpeakers().EndpointVolume
    if mode in ("mute","unmute"):
        expected = int(mode=="mute")
        end.SetMute(expected,None)
        if end.GetMute()!=expected:
            return False,"Mute state did not change"
        return True,"Muted" if expected else "Unmuted"
    value = int(mode) if mode.isdigit() else round(end.GetMasterVolumeLevelScalar()*100)+(10 if mode=="up" else -10)
    value = max(0,min(100,value))
    end.SetMasterVolumeLevelScalar(value/100,None)
    actual = round(end.GetMasterVolumeLevelScalar()*100)
    return actual==value,f"Volume {actual}%"+(" (muted)" if end.GetMute() else "")

def pointer(spec):
    import win32api as api
    import win32con as c
    if spec.startswith("move "):
        _,x,y = spec.split()
        point = int(x),int(y)
        if not api.MonitorFromPoint(point,0):
            return False,"Outside display"
        api.SetCursorPos(point)
        return api.GetCursorPos()==point, f"Cursor at {api.GetCursorPos()}"
    if spec.startswith("scroll "):
        api.mouse_event(c.MOUSEEVENTF_WHEEL,0,0,int(spec.split()[1])*120,0)
    else:
        down,up = (c.MOUSEEVENTF_RIGHTDOWN,c.MOUSEEVENTF_RIGHTUP) if spec=="right click" else (c.MOUSEEVENTF_LEFTDOWN,c.MOUSEEVENTF_LEFTUP)
        for _ in range(2 if spec=="double click" else 1):
            api.mouse_event(down,0,0,0,0)
            api.mouse_event(up,0,0,0,0)
    return True,"Mouse input sent"

# Read accessibility names locally. User text never becomes PowerShell code.
_UI = r"""
$ErrorActionPreference='Stop'
[Console]::OutputEncoding=[Text.Encoding]::UTF8
Add-Type -AssemblyName UIAutomationClient,UIAutomationTypes
$root=[Windows.Automation.AutomationElement]::FromHandle([IntPtr]([long]$env:PET_WINDOW))
$condition=New-Object Windows.Automation.PropertyCondition([Windows.Automation.AutomationElement]::ControlTypeProperty,[Windows.Automation.ControlType]::Button)
$items=$root.FindAll([Windows.Automation.TreeScope]::Descendants,$condition)
$visible=@($items | Where-Object { $_.Current.IsEnabled -and !$_.Current.IsOffscreen -and $_.Current.Name })
if (!$env:PET_BUTTON) {
  $visible | Select-Object -First 40 | ForEach-Object {$_.Current.Name}
} else {
  $found=@($visible | Where-Object {$_.Current.Name.Trim() -eq $env:PET_BUTTON})
  if ($found.Count -ne 1) {exit 3}
  $found[0].GetCurrentPattern([Windows.Automation.InvokePattern]::Pattern).Invoke()
  'Button invocation sent'
}
"""
def buttons(hwnd,name):
    result = subprocess.run(["powershell.exe","-NoProfile","-NonInteractive","-Command",_UI],
        env=dict(os.environ,PET_WINDOW=str(hwnd),PET_BUTTON=name),creationflags=subprocess.CREATE_NO_WINDOW,
        capture_output=True,encoding="utf-8-sig",errors="replace",timeout=6)
    if result.returncode or not result.stdout.strip():
        return False,"No unique accessible button found or app does not support this action"
    return True,", ".join(result.stdout.strip().splitlines())

def target_window(rules):
    from src import privacy
    windows = privacy.windows()
    if not windows:
        raise ValueError("Open the target window first")
    target = windows[0]
    privacy.check_windows(windows,target.rect,rules,target)
    return target

def sequence(actions,run):
    messages=[]
    for i,action in enumerate(actions,1):
        ok,msg=run(action)
        messages.append(f"{i}. {msg}" if len(actions)>1 else msg)
        if not ok:
            if i<len(actions):
                messages.append(f"Stopped. Skipped {len(actions)-i} step(s).")
            break
    return " • ".join(messages)

def attempt(action,execute):
    # Repeating an absolute set is safe. Never repeat relative changes or clicks.
    retry = action.kind in ("volume","brightness") and action.target.isdigit()
    for n in range(2 if retry else 1):
        ok,msg = execute(action)
        if ok:
            break
        if retry and n==0:
            time.sleep(.15)
    return ok,msg+(" (retried once)" if n else "")
