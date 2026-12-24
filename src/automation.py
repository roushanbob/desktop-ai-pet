"""Explicit human commands only. Never parse model replies or page text here."""
import re
import time
from src import pet_queue


def parse(raw):
    t = re.sub(r"^(?:hey )?(?:chotu|bob|pet|छोटू)[, ]+", "", raw.strip(), flags=re.I)
    m = re.fullmatch(r"(?:/queue|queue(?: message)?|next message|अगला मैसेज|agla message|(?:jab )?(?:chat(?:\s?gpt)?|gemini|reply|response|kaam|kam)(?: ka (?:kam|kaam|reply|response))? (?:khatam|khatm|complete|finish) (?:ho jaye|ho gaya|ho)(?: to)?(?: ye| ya)?(?: type karke| type krka)?(?: send kar dena| send kr dena| bhejna| bhej dena)?)\s*[: ]\s*(.+)",t,re.I|re.S)
    if m:
        return 'queue',m[1].strip()
    original=t
    t=t.rstrip(" .!?।")
    if t.lower() in ('/stop','stop automation','stop queue','ruk jao','रुक जाओ','cancel queue'):
        return 'stop',''
    if t.lower() in ('/pair','pair browser','browser pair karo'):
        return 'pair',''
    if t.lower() in ('/queue','/status','queue status'):
        return 'status',''
    m=re.fullmatch(r'(?:keyboard type|type text|टाइप करो|type karo)[: ]+(.+)',original,re.I)
    if m:
        return 'type',m[1]
    s=t.lower().replace('माउस','mouse').replace('क्लिक','click').replace('करो','karo').replace('स्क्रॉल','scroll').replace('नीचे','down').replace('ऊपर','up').replace('एंटर','enter').replace('दबाओ','dabao')
    s=re.sub(r' (?:karo|kar do|kr do|dabao|press karo|le jao|move karo)$','',s)
    s=re.sub(r'^(?:mouse |keyboard |press )','',s).strip()
    s=s.replace('control plus ', 'ctrl ').replace('ctrl plus ', 'ctrl ')
    if s in ('click','left click','right click','double click','यहाँ click','yahan click'):
        return 'pointer',s if s in ('right click','double click') else 'click'
    m=re.fullmatch(r'(?:move (?:to )?|drag (?:to )?)(-?\d{1,5})[, ]+(-?\d{1,5})',s)
    if m:
        return 'pointer',s.split()[0]+' '+m[1]+' '+m[2]
    m=re.fullmatch(r'(?:move )?(left|right|up|down|upar|neeche)(?: side)?(?: (\d{1,4})(?: pixels?)?)?',s)
    if m and t.lower().startswith(('mouse ','move ','माउस ')):
        return 'relative',m[1]+' '+(m[2] or '100')
    m=re.fullmatch(r'(?:scroll (up|down|upar|neeche|niche)|(upar|neeche|niche|up|down) scroll)(?: ([1-9]))?',s)
    if m:
        return 'pointer','scroll '+('' if (m[1] or m[2]) in ('up','upar') else '-')+(m[3] or '3')
    m=re.fullmatch(r'(?:click button|button click|click on button) (.{1,70})',s)
    if m:
        return 'button',m[1]
    key={'ctrl c':'copy','ctrl v':'paste','ctrl a':'select_all','select all':'select_all','ctrl z':'undo','ctrl s':'save','enter':'enter','copy':'copy','paste':'paste','undo':'undo','tab':'tab','backspace':'backspace'}
    s=re.sub(r'^(?:control|ctrl)[ +]+','ctrl ',s)
    if s in key:
        return 'key',key[s]


def point(spec,start):
    parts=spec.split()
    if parts[0] in ('move','drag'):
        return tuple(map(int,parts[1:]))
    if parts[0] in ('up','down','left','right','upar','neeche'):
        dx,dy={'left':(-1,0),'right':(1,0),'up':(0,-1),'down':(0,1),'upar':(0,-1),'neeche':(0,1)}[parts[0]]
        return start[0]+dx*int(parts[1]), start[1]+dy*int(parts[1])
    return start


def perform(owner,kind,spec,chat):
    import win32api as api
    import win32gui as gui
    import win32con as c
    from src import pc_control as pc, pc_targets, pc_plus, privacy, dictation_ui
    windows=[w for w in pc._list_user_windows() if not w[3]]
    if not windows:
        return 'Open the target app first.'
    win=windows[0]
    hwnd,title,app,_=win
    rules=owner._settings.blocked_apps
    terms=privacy.PRIVATE+tuple(x.strip().lower() for x in rules.splitlines() if x.strip())
    if not app or any(x in (app+' '+title).lower() for x in terms):
        return 'Private or blocked app. No input sent.'
    start=api.GetCursorPos()
    pointer=kind in ('pointer','relative')
    dest=point(spec,start) if pointer else start
    label=f'{kind}: {spec}\nTarget: {app} | {title}'
    if pointer:
        label+=f'\nFrom {start} to {dest}. The cursor will return to the selected point.'
    if len(spec)>2000 or any(ch in spec for ch in ("\r","\n","\x00")):
        return 'Use a short single-line command.'
    marker=owner._automation_epoch
    if not owner._pc_confirm(label,chat) or marker!=owner._automation_epoch or not owner._pc_allowed():
        return 'Cancelled.'
    if not pc_targets.activate(win) or not pc_targets.still_same(win) or dictation_ui.modifiers():
        return 'Window changed or modifier held. Cancelled.'
    if kind=='button':
        return pc_plus.buttons(hwnd,spec)[1]
    if kind in ('type','key'):
        return pc_targets.key_action(win,pc.PCAction('type_text' if kind=='type' else 'hotkey',spec,label),rules)[1]

    def verify(p):
        hit=gui.WindowFromPoint(p)
        if not hit or (hit!=hwnd and not gui.IsChild(hwnd,hit)) or gui.GetForegroundWindow()!=hwnd:
            raise ValueError('Point outside confirmed app. Move the cursor into it first.')
    verify(dest)
    if any(api.GetAsyncKeyState(k)&0x8000 for k in (1,2,4)):
        return 'Release the mouse buttons first.'
    if spec.startswith('drag '):
        verify(start)
        api.SetCursorPos(start)
        api.mouse_event(c.MOUSEEVENTF_LEFTDOWN,0,0,0,0)
        try:
            for i in range(1,21):
                p=tuple(round(a+(b-a)*i/20) for a,b in zip(start,dest))
                verify(p)
                api.SetCursorPos(p)
                time.sleep(.012)
        finally:
            api.mouse_event(c.MOUSEEVENTF_LEFTUP,0,0,0,0)
        return 'Drag input sent.'
    api.SetCursorPos(dest)
    if api.GetCursorPos()!=dest:
        return 'Could not position pointer.'
    if kind=='relative' or spec.startswith('move '):
        return f'Cursor at {dest}'
    verify(dest)
    return pc_plus.pointer(spec)[1]


def pair(owner):
    from PySide6.QtWidgets import QInputDialog
    q=owner._pet_queue
    if not owner._pc_allowed():
        return 'Enable PC Control and unlock the pet first.'
    if q.bound and not owner._pc_confirm('Disconnect current conversation and discard queued messages',False):
        return 'Cancelled.'
    q.reset()
    q.start()
    QInputDialog.getText(owner._chat if owner._chat.isVisible() else None,'Pair one conversation',
        'Copy this temporary code into Desktop AI Pet extension. Do not share it.',text=q.token)
    return 'Use the extension on your selected ChatGPT or Gemini conversation.'


def handle(owner,raw,chat=False):
    from src import spoken_controls
    control=spoken_controls.parse(raw,getattr(getattr(owner,"_settings",None),"pet_name",""))
    if control:
        try:
            info=spoken_controls.run(owner,control,chat)
        except Exception as exc:
            info="Pet control failed: "+str(exc)[:140]
        if info:
            owner._chat.append_system_note(info)
            if not chat:
                owner._pet.show_bubble(info,3500)
        return True
    cmd=parse(raw)
    if not cmd:
        return False
    kind,spec=cmd
    try:
        if not hasattr(owner,'_pet_queue'):
            return False
        q=owner._pet_queue
        if kind=='stop':
            owner._automation_epoch+=1
            q.reset()
            msg='Queue stopped. Pair again to restart.'
        elif not owner._pc_allowed():
            msg='PC control paused.'
        elif kind=='pair':
            msg=pair(owner)
        elif kind=='status':
            msg=f'{q.status} | {len(q.items)} waiting. Use /pair then /queue message one || message two'
        elif kind=='queue':
            target=q.bound
            if not target:
                msg='Use /pair first. Then pair the selected conversation in the browser extension.'
            else:
                tasks=[x.strip() for x in spec.split('||')]
                if len(tasks)>10 or any(not t or len(t)>2000 for t in tasks):
                    raise ValueError('Use 1 to 10 messages with up to 2000 characters each.')
                if owner._pc_confirm('Automatically send in order after replies at '+target[0]+'\n\n'+'\n'.join(f'{i}. {x}' for i,x in enumerate(tasks,1)),chat):
                    q.add(target,tasks)
                    msg=f'{len(q.items)} queued. Keep the selected tab open. /stop cancels.'
                else:
                    msg='Queue unchanged.'
        else:
            msg=perform(owner,kind,spec,chat)
    except Exception as e:
        msg='Automation stopped: '+str(e)[:160]
    owner._chat.append_system_note(msg)
    if not chat:
        owner._pet.show_bubble(msg,4200)
    return True
