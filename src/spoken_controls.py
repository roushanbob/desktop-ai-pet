"""Voice equivalents for pet controls. Match complete utterances only."""
import re
from dataclasses import replace

PAGES = {
    0: 'pet settings|apni settings|chotu settings|general settings|पेट सेटिंग्स|अपनी सेटिंग्स',
    1: 'model settings|gemini settings',
    2: 'wake word settings',
    3: 'pet smart settings|smart settings',
    4: 'memory settings|memory manager|मेमोरी सेटिंग्स',
    5: 'privacy settings|screen privacy',
    6: 'character settings|skins|skin settings|companion settings',
    7: 'habit settings|habits',
    8: 'reminder manager|reminders manager|reminder settings|reminder calendar|task manager pet|रिमाइंडर मैनेजर',
    9: 'voice typing settings|pc control settings',
    10: 'shortcuts|shortcut settings|custom shortcuts',
    11: 'audio settings|audio quality'
}
ALIASES = {
    'typing':'voice typing shuru karo|voice typing start karo|voice typing chalu karo|voice typing on karo|voice typing kholo|voice typing open karo|open voice typing|typing wala kholo|typing mode kholo|voice typing shuru kar do|typing shuru kar do|start voice typing|start dictation|typing shuru karo|typing start karo|typing chalu karo|typing mode on karo|वॉइस टाइपिंग शुरू करो|वॉइस टाइपिंग चालू करो|टाइपिंग शुरू करो|वॉइस टाइपिंग स्टार्ट करो',
    'hide':'hide pet|pet hide karo|gayab ho jao|gayab ho ja|chhup jao|hide yourself|गायब हो जाओ|छुप जाओ',
    'show':'show pet|pet dikhao|pet show karo|wapas aao|vapas aao|वापस आओ|पेट दिखाओ',
    'lock':'privacy lock|privacy lock lagao|privacy lock on karo|lock privacy|mic aur screen lock karo|प्राइवेसी लॉक लगाओ',
    'voice_on':'start voice chat|start live voice|voice chat chalu karo|voice chat shuru karo|voice on karo|आवाज चालू करो',
    'voice_off':'stop voice chat|stop live voice|voice chat band karo|voice off karo|voice band karo|वॉइस बंद करो',
    'area':'select screen area|select screen region|screen area select karo|screen ka area select karo|स्क्रीन एरिया सेलेक्ट करो',
    'larger':'pet bada karo|size bada karo|apni size badi karo|apna size bada karo|pet size badhao|size badi karo|apni size badi kar do|make pet bigger|साइज बड़ा करो',
    'smaller':'pet chhota karo|pet chota karo|size chhota karo|apni size chhoti karo|apna size chota karo|pet size kam karo|size chhoti karo|apni size choti karo|make pet smaller|साइज छोटा करो',
    'nextskin':'character change karo|apna character change karo|character badlo|change character|change pet skin|skin badlo|कैरेक्टर बदलो',
    'stopfocus':'stop focus|stop focus mode|focus mode band karo|focus band karo|फोकस मोड बंद करो',
    'dnd':'toggle dnd|toggle do not disturb|dnd toggle karo',
    'buddy':'open buddy|buddy kholo|plans kholo',
}
LOOKUP={name:key for key,values in ALIASES.items() for name in values.split('|')}
PAGE={name:i for i,names in PAGES.items() for name in names.split('|')}


def clean(text):
    return ' '.join(text.casefold().strip(' .,!?:।').split())


def parse(text,pet_name=''):
    t=clean(text)
    for name in (pet_name,'hey chotu','chotu','bob','छोटू','हे छोटू','please'):
        if name:
            t=re.sub('^'+re.escape(clean(name))+r'[, ]+', '', t,count=1)
    t=re.sub(r'\bkr[o]?\b','karo',t)
    if t.startswith(("ctrl shift ","ctrl+shift+","control shift ","control plus shift plus ")) and combo(t):
        return "custom",t
    if t in LOOKUP:
        return LOOKUP[t],''
    m=re.fullmatch(r'open (.+)|(.+?) (?:kholo|khol do|open karo|dikhao|खोलो)',t)
    if m:
        page=m[1] or m[2]
        if page in PAGE:
            return 'page',PAGE[page]
    if t in ('open pet chat','pet chat kholo','chat window kholo','close pet chat','pet chat band karo'):
        return ('chat_hide' if 'close' in t or 'band' in t else 'chat_show'),''
    m=re.fullmatch(r'(?:start )?(?:focus mode|focus timer|फोकस मोड)(?: (\d{1,3})(?: min| minutes?| minute ka| मिनट)?)?(?: shuru karo| chalu karo| start karo| शुरू करो)?',t)
    if m:
        return 'focus',m[1] or '25'
    m=re.fullmatch(r'(?:set pet size|pet size|size) (\d{2,3})(?: pixels?)?(?: karo)?',t)
    if m:
        return 'size',int(m[1])
    m=re.fullmatch(r'(?:set skin|skin|character|pet skin) (.+?)(?: karo| lagao| bana do)?',t)
    if m:
        return 'skin',m[1]
    m=re.fullmatch(r'(?:run shortcut|shortcut|शॉर्टकट) (.+?)(?: chalao| run karo| चलाओ)?',t)
    if m:
        return 'custom',m[1]


def combo(text):
    value=clean(str(text)).replace("control","ctrl").replace(" plus "," ")
    parts=re.split(r"[ +]+",value)
    if len(parts)<2 or not set(parts[:-1])<=set(("ctrl","shift","alt","win")):
        return None
    return tuple(sorted(parts[:-1]))+(parts[-1],)


def custom(owner, name, chat):
    keys=combo(name)
    if keys:
        for field,actions in (
            ("shortcut_privacy_lock",("lock","lock")),
            ("shortcut_voice_typing",("typing","typing")),
            ("shortcut_toggle_pet",("hide","show")),
            ("shortcut_toggle_voice",("voice_off","voice_on")),
        ):
            if combo(getattr(owner._settings,field,""))==keys:
                if field=="shortcut_toggle_pet":
                    on=owner._pet.isVisible()
                elif field=="shortcut_toggle_voice":
                    on=owner._live.is_active() or owner._fallback_voice.is_active()
                else:
                    on=False
                return run(owner,(actions[0 if on else 1],""),chat)
    if not owner._pc_allowed() or getattr(owner,'_voice_shortcut_running',False):
        return 'Shortcut unavailable.'
    rows=[r for r in owner._settings.custom_shortcuts if isinstance(r,dict)]
    matches=[r for i,r in enumerate(rows,1) if name in
             (str(i),clean(str(r.get('name',''))),clean(str(r.get('command','')))) or (keys and combo(r.get('keys',''))==keys)]
    if len(matches)!=1 or not matches[0].get('command'):
        return 'Use a unique shortcut name or number in Settings > Shortcuts.'
    command=matches[0]['command']
    if not owner._pc_confirm('Run saved shortcut '+name+'?\n'+command,chat):
        return 'Cancelled.'
    owner._voice_shortcut_running=True
    try:
        owner._on_custom_shortcut(command)
    finally:
        owner._voice_shortcut_running=False


def run(owner,cmd,chat=False):
    action,arg=cmd
    if action=='lock':
        owner._emergency()
        return
    if owner._locked or owner._settings_open or owner._reviewing:
        return 'Pet controls paused.'
    s=owner._settings
    if action=='typing':
        if owner._voice_typing.is_active():
            return 'Voice typing already active.'
        if chat:
            from PySide6.QtCore import QTimer
            owner._chat.hide()
            owner._pet.show_bubble('Click the text field within 3 seconds.',2800)
            QTimer.singleShot(3000,lambda: start_if_ready(owner))
        else:
            start_if_ready(owner)
    elif action=='hide':
        owner.hide_pet()
    elif action=='show':
        owner.show_pet()
    elif action in ('chat_show','chat_hide'):
        if owner._chat.isVisible()!=(action=='chat_show'):
            owner.toggle_chat_popup()
    elif action=='voice_off':
        owner._local('quiet','',voice=True)
    elif action=='voice_on':
        if not (owner._live.is_active() or owner._fallback_voice.is_active()):
            owner.toggle_voice_session()
    elif action=='page':
        owner.open_settings(page=arg)
    elif action in ('focus','stopfocus','dnd','buddy'):
        owner._local(action,arg,voice=not chat)
    elif action=='custom':
        return custom(owner,arg,chat)
    elif action=='area':
        return select_area(owner)
    elif action in ('skin','nextskin','larger','smaller','size'):
        from src import skins,config
        if action in ('skin','nextskin'):
            choices=skins.options()
            if action=='nextskin':
                idx=choices.index(s.skin) if s.skin in choices else -1
                skin=choices[(idx+1)%len(choices)]
            else:
                skin=next((x for x in choices if clean(x)==arg),None)
                if not skin:
                    return 'Try Skin Panda, Skin Robo or open character settings.'
            updated=replace(s,skin=skin)
        else:
            size=arg if action=='size' else min(220,max(100,s.pet_size+(20 if action=='larger' else -20)))
            if not 100<=size<=220:
                return 'Choose a pet size between 100 and 220.'
            updated=replace(s,pet_size=size)
        config.save_settings(updated)
        s.skin,s.pet_size=updated.skin,updated.pet_size
        owner._pet.set_pet_size(s.pet_size)
        owner._refresh_companion()
        return f'{s.skin} | {s.pet_size} px'


def start_if_ready(owner):
    from src import dictation_ui
    if owner._locked or owner._settings_open or owner._reviewing or owner._voice_typing.is_active():
        return
    target=dictation_ui.focus()
    if not target or target[0] in owner._own_hwnds():
        owner._pet.show_bubble('Click an external text field first, then say Start voice typing.',3500)
        return
    owner.toggle_voice_typing(hold=False)


def select_area(owner):
    from src.privacy_ui import Selector
    if owner._settings.screen_mode in ('Privacy Mode','Active Window Only','Ask Every Time'):
        return 'Choose Balanced or Selected Area Only in Privacy for this shortcut.'
    if not owner._settings.effective_api_key():
        return 'Set a Gemini key before asking about the screen.'
    owner._reviewing=True
    try:
        picker=Selector()
        if not picker.exec() or owner._locked:
            return 'Selection cancelled.'
    finally:
        owner._reviewing=False
    owner._on_highlight_captured(picker.points,force_review=True)
