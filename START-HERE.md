# Desktop AI Pet 3.1.1 • Windows

**Version 3.1.1** | [Voice mouse, keyboard and ChatGPT/Gemini queue setup](AUTOMATION.md). Load the included browser-extension folder separately for automatic follow-ups.


## Apne features kaise dekhein

Chat mein /features ya Tum kya kya kar sakte ho? likhein. Version ke liye /version.
List local hai. ON ka matlab setting enabled hai. Mic, hardware, model aur internet
alag se zaroori ho sakte hain. Voice mein updates ke liye naya session shuru karein.

## Voice shortcuts

[Voice commands in README](README.md#voice-shortcuts-in-v311) mein saare examples hain. Text field focus karke normal voice mein Voice typing shuru karo bolein. Privacy lock ke baad tray se resume karein.

## Quick start

1. Pet band karke ZIP ko naye folder mein extract karein. Python 3.11 ke saath
   pehli baar `Setup-and-Check.bat` chalayein. Internet chahiye.
2. Har baar `Start-Pet.bat` se start karein. Ye installed package versions
   automatically check karta hai. Missing package ho to setup dobara chalayein.
3. Pet band karke `Windows-Diagnostics.bat` se local checks chala sakte hain.
   Ye selected mic, default output ke supported formats, speech detector,
   speed filter, keyboard aur Windows libraries check karta hai. Ye recording
   nahi karta. Asli awaaz ke liye Settings > Audio Quality mein test karein.

Auto aur Noisy Room mein noise estimate ab recent frames ka median use karta hai.
Speed filter fail ho ya chhoti clip kat rahi ho to normal speed use ho sakti hai.
Stream fail hone par 10 seconds mein 3 retries tak hoti hain. Explicitly
selected mic missing ho to doosra mic automatic use nahi hoga. USB dobara
lagane ke baad bhi detect na ho to pet restart karke mic select karein.
Output 48 kHz mono ya stereo par switch kar sakta hai. Disconnect ke dauran
kuch words miss ho sakte hain.

## Manual installation

Purana pet band karein. ZIP extract karein. Jis folder me requirements.txt hai, usme PowerShell kholkar ye commands chalayein. Python 3.11 aur pehli baar packages download karne ke liye internet chahiye.

```powershell
py -3.11 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe -m src.main
```

Agar aap existing virtual environment use karte hain, usme updated requirements install karein. Windows volume ke liye pycaw add hua hai. Next time sirf last command chalani hai.
 
## Optional Windows setup aur test

ZIP ko naye folder mein extract karein aur pet band rakhein. Python 3.11 aur
internet ke saath `Setup-and-Check.bat` double-click karein. Ye upar ke
manual installation ka alternative hai. Ye isi folder ki `.venv` banata ya
reuse karta hai, project dependencies aur pytest install karta hai, phir
audio aur keyboard tests chalata hai. Windows par sounddevice wheel mein
PortAudio included hai. Success ke baad upar wali last command se pet
start karein. Ye checks asli mic, speakers ya global shortcuts ko verify
nahi karte. Full suite ke liye PowerShell mein
`.\.venv\Scripts\python.exe -m pytest -q -rs tests` chalayein.

## Settings • 2.8.0

Pet ke tray menu se Settings kholein. Baayi taraf category chunein. Neeche **Save Changes** dabayein. **Cancel** se unsaved choices discard ho jaati hain.

- **General & API** me reply language aur Settings panel ke colours (Midnight, Ocean, Forest) chunein. API key aur apna pet name type ya paste karein.
- **Voice & Models** me Auto recommended hai. Key detect hone par account ke available models dikhte hain. Voice, memory aur silence timeout list se chunein.
- **Audio Quality** me mic, room, sensitivity, EQ, speed aur volume chunein. Medium aur Normal se shuru karein. Purani custom percentage bhi list me dikhegi agar saved hai.
- **Wake Word** optional hai. **Pet & Smart** me size slider, sleep timer aur switches hain. **Companion** se skin aur personality chunein.
- **Habits** me hours aur gap list se chunein. **Friendship** me date, hour, minute chunein aur message likhkar **Add reminder** dabayein.
- **Memory** me personal notes likhein. **Privacy** me common apps list se add karein. Apne keywords bhi likh sakte hain.
- **PC & Typing** me routine preset add karein ya apna routine likhein. Script, tone aur offline speech model chunein. Tiny aur Base badalne par restart karein.
- **Shortcuts** me button click karke keys ek saath dabayein. Esc se recording cancel hoti hai. Custom shortcut ke liye **Record keys**, command aur **+ Add** chunein. Doosre apps ke shortcuts ke saath conflict ho sakta hai.
- **Reset to Defaults** preferences aur built-in shortcuts ko reset karta hai. API key, personal text, tasks, reminders, custom shortcuts aur screen privacy choices bachi rehti hain. Save se pehle changes check karein, khaas kar PC Control jo default me on hai.

## Hinglish voice • 2.7.0

- **Ctrl+Shift+V** se voice commands use karein. Ek baar me ek kaam bolein, jaise `Chrome kholo`, `aawaz thodi kam karo`, `aadhe ghante ka timer` ya `kal subah saade saat baje meeting yaad dilana`.
- **Ctrl+Shift+Space** se focused text box me typing karein. Pehle Notepad me try karein. Typing ke dauran `Chrome kholo` text hai. PC commands ke liye typing finish karein.
- Roman letters ke liye **Roman Hindi** chunein. Normal typing me `question mark`, `nayi line` aur `rahul at the rate gmail dot com` try karein. **Raw Exact** pehchane hue text ki formatting skip karta hai. Alag se bole gaye editing commands phir bhi kaam karte hain.
- **Settings → PC & Typing → Offline speech model** me Tiny default hai. Agar Hindi words galat sunai dein to Base try karke app restart karein. Base ko zyada memory aur CPU lag sakta hai. Model ZIP me nahi hai. Pehli baar download ke liye internet chahiye.
- Offline typing ke liye **Fast Offline** use karein. **Clean (Smart)** me API key ke saath voice audio Gemini ko online bheja ja sakta hai. Private text ke liye Fast Offline chunein.
- Synthetic Hindi test me Tiny ne ek baar 30% ko 3% suna. Numbers, reminder ka time aur message send karne se pehle text check karein. Apne mic aur accent par result alag ho sakta hai.

## Daily use • 2.6.0

[PC commands, safety settings aur routines](#pc-control-260)

Chat mein ye examples try karein. Commands bolne ke liye Voice dabayein.

| Kaam | Example |
| --- | --- |
| Chrome ya volume | `Bhai Chrome chala de` · `Awaj thodi kam kar` |
| Pending tasks aur aaj ke reminders | **Today** ya `aaj kya karna hai` |
| Task jodna aur complete karna | `Add task Buy milk` · `task 1 done` |
| Short note | `Note kar le pen lana` · **Notes** · `/delnote 1` |
| Ek baar reminder | `10 min baad pani yaad dilana` · `kal subah 8 baje call yaad dilana` |
| Roz ka reminder | `Roz shaam 7 baje walk yaad dilana` |
| Reminders dekhna | `/reminders` · edit ya delete ke liye `/buddy` |
| Last reminder 10 minute baad phir sunna | Alert ke baad `snooze` likhein |
| Quick timer | `5 minute ka timer lagao` · **Timer** · `timer pause` · `timer resume` · `timer cancel` |
| Pichhla text answer samajhna | **Simplify** ya **Example** dabayein |
| Voice rokna | Voice button dabayein ya chat mein `bas` likhein |

Agar pet time pooche to 90 seconds mein `subah` ya `shaam` likhein. Agar message pooche to `message pani peena` likhein. Save hone ke baad pet jo date aur time dikhaye, use check kar lein. Daily entry edit karte waqt `[daily]` rehne dein.

- Today mein sabhi pending tasks, aaj ke reminders aur overdue reminders dikhte hain. Task ki date apne aap set nahi hoti.
- Reminder minute ke hisaab se save hota hai. Relative time next minute tak round up ho sakta hai. App khula rakhein. Pending reminders ka check lagbhag har second hota hai. DND, focus aur busy session mein alert late aa sakta hai. Restart ke baad overdue reminder aa sakta hai. Quick timer app band karne par khatam hota hai. Timer controls sabse naye active quick timer par lagte hain.
- Notes, tasks aur reminders Windows settings.json mein plain text mein rehte hain. Secret information save na karein. Chat clear karne se ye entries delete nahi hoti. Chat mein daily commands local hain. Gemini Live voice internet par audio bhejti hai. Offline voice ke liye Quota-Saver Voice aur offline voice commands enable karein. Whisper model ko pehli baar download karna pad sakta hai. Agar command pehchaani nahi gayi aur key available hai to fallback audio Gemini ko ja sakta hai.
- Simplify aur Example ke liye Gemini key aur recent text chat chahiye. Screen capture ke liye alag screen buttons hain. Voice se kaam karne par final result pet ke bubble ya chat mein check karein.

## Smart Voice Reminders

Chat ya Ctrl+Shift+V voice commands use karein. Voice Typing ka shortcut sirf dictation ke liye hai.
Settings > Friendship > Speak reminders aloud with the Windows voice default on hai.
Pet saved time aur due message ko Windows SAPI se locally padhne ki koshish karta hai.
Windows ka output unmute rakhein. Hindi text ke liye installed SAPI Hindi voice use hoti hai
agar available ho, warna default Windows voice. Pronunciation vary kar sakta hai.
Speech unavailable ho to bhi bubble aur Windows notification ka request aayega.

- Aaj raat 10 baje yaad dilana ki Dawa leni hai
- 10 tareekh ko 6 AM meeting yaad dilana
- 15 August 2030 ko shaam 6 baje Party yaad dilana
- Har Monday ko 9 AM Team call yaad dilana
- Har mahine ki 10 tarikh ko 6 PM Bill yaad dilana
- Har saal 15 August 8 AM Holiday yaad dilana
- 12 May 9 AM Mummy birthday yaad dilana
- Kal ke saare reminders batao
- Meeting wala reminder cancel kar do
- Meeting 6 ki jagah 8 baje kar do
- Meeting wala reminder 8 PM kar do
- 15 minute baad dobara yaad dilana

Local PC date aur clock use hote hain. Numeric date DD/MM/YYYY ya YYYY-MM-DD rakhein.
Month missing ho to agli matching date. Year missing ho to agla matching month/day.
Birthday aur anniversary day/month ke saath yearly repeat hote hain. Invalid day
skip hota hai (31 aur leap day). Normal one-time entry ke liye chat mein
`/remind 2030-08-15 18:30 Party` use kar sakte hain. Saved time check karein.
Ambiguous time par AM/PM dein. Time missing ho to 90 seconds mein 6 AM jaisa
answer dein. Message missing ho to `message Dawa lena` bolein. Voice button phir
dabana pad sakta hai. Reschedule mein AM/PM na bolne par purana period use hota hai.
Cancel ya change sirf unique matching reminder par hoga. Repeat ko cancel karne par
poori series cancel hoti hai. Snooze se last alert ka extra one-time reminder banta hai.

PC on, awake aur pet running hona chahiye. Privacy lock, DND, settings, ghost,
focus, dictation ya busy voice/chat ke dauran alert ruk sakta hai. Baad mein
missed reminder milta hai, repeat ke missed alerts ek baar aate hain.
Windows notifications aur spoken reminders aas-paas ke log sun/dekh sakte hain.
Daily, weekly, monthly, yearly entry edit karte waqt [daily], [weekly], [monthly]
ya [yearly] tag rehne dein. Limit 50 entries.

## Audio Quality 2.4

Purane setup me bhi updated requirements install karein. Is version me SciPy, PyAV aur faster-whisper ka local Silero speech detector use hota hai.

1. Settings → Audio Quality kholein. Microphone me Windows default ya apna USB/headset mic select karein.
2. Room profile me Auto se shuru karein. Fan ho to Noisy Room try karein. Fan normal speed par chalne dein, Calibrate dabayein aur 2 seconds chup rahein.
3. Record dabakar 4 seconds normal awaaz me bolein. Play original aur Play cleaned se compare karein. Yeh local test hai. Sample Settings close karne par clear hota hai. General & API ka Voice check alag Gemini test hai.
4. Halka bolne par shabd miss hon to sensitivity 110–120% try karein. Background se false triggers hon to 85–95% try karein. Har change ke baad naya sample record karein.
5. Voice EQ me Clear, Natural ya Warm choose karein. Pet volume 10–150% aur speaking speed 80–125% hai. Aaram se sunne ke liye pehle 95% speed try karein. Ye controls pet ke replies ke liye hain, Windows master volume aur test recording ke liye nahi.
6. Save Changes dabayein. Pet ko bolkar dekhein. Naya mic device list me na aaye to app restart karein.

| Profile | Kab use karein |
| --- | --- |
| Auto | Room ke noise level ke saath adaptive gain aur noise filtering |
| Quiet Room | Kam noise me halki filtering |
| Noisy Room | Fan aur steady low-frequency hum ke liye stronger filtering |
| Headphones | Speaker echo subtraction skip karta hai |
| Low CPU | Neural detector aur echo subtraction ki jagah lightweight volume detection |

Gemini Live, dictation, offline commands aur wake word me selected mic use hota hai. Echo reduction pet ke playback se match hone wali awaaz ko kam karta hai. Doosre apps ki music, TV ya room ki har reflection remove nahi hogi. Pet apni baat khud interrupt kare to headphones try karein ya PC & Typing me Allow Mid-Speech Interrupt off karein. Interrupted network par audio gaps phir bhi aa sakte hain.

## Live voice typing

1. Settings > PC & Typing mein Enable Voice Typing, Continuous aur Type my exact words on rakhein. Push-to-talk off rakhein. Exact mode AI rewriting aur automatic punctuation skip karta hai. Professional ya Clean formatting ke liye exact switch off karein.
2. Notepad mein cursor rakhein. Ctrl+Shift+Space dabakar keys chhod dein. Neeche waveform wali bar mein X cancel, pause aur green check finish hai. Dobara shortcut se bhi finish kar sakte hain.
3. Local Whisper model load hone ke baad bolte waqt temporary text update hota hai. Normal typing mein lagbhag 0.8 second aur translation mein 1.6 second ke intervals par drafts try hote hain. Model speed aur internet se delay ho sakta hai. Pause par final words update hote hain. Pehli baar Tiny ya Base model download ke liye internet lag sakta hai.
4. Live cursor drafts regular Windows Edit aur RichEdit controls (up to 65,535 UTF-16 units) mein hain. Browser/custom fields mein bar par preview aur pause ke baad insertion hota hai. Password, protected ya elevated fields mein use na karein. Focus ya cursor change hone par purana draft reh sakta hai. Esc final text ko undo nahi karta. Push-to-talk mein keys chhodne par text aata hai.
5. Har command alag bolein aur ek chhota pause dein. “Translate karke likho” se English mode (EN), “Hindi mein translate karke likho” se Hindi mode (HI). Ab agla sentence bolein. “Translation band karo” se original typing. Har session normal typing se shuru hota hai. Sirf “English mein likho” script badalta hai.
6. Fast Offline mode mein English translation local multilingual Whisper se hoti hai. Hindi translation ke liye Gemini key aur online mode chahiye. Online mode mein audio aur translation ke liye transcript Gemini ko bheja ja sakta hai. Speech recognition aur translation mein galti ho sakti hai. Send karne se pehle check karein.
7. “Ye hata do” last phrase, “meeting hata do” last matching word, “kal ki jagah aaj likho” last match replace karta hai. Edits current session ke recent 1,500 characters mein isi line par verify hote hain. Unsupported fields mein edit skip ho sakta hai. “Sab hata do” ke baad Clear all click karne par poora field clear ho sakta hai.

### Commands ko alag se boliye

| Bolein | Result |
| --- | --- |
| typing band karo / stop typing | Recording finish |
| thoda ruko / fir se shuru karo | Voice pause / resume |
| nayi line / new paragraph | Line break / paragraph |
| galti ho gayi / undo | App ka Undo |
| pichla word hatao | Ctrl+Backspace |
| pichla sentence hatao | Last dictated sentence ko verify karke delete, sirf supported editors me |
| Hindi mein likho / English mein likho / Hinglish mein likho | Current session ki script badle |
| dobara likho | Pichhla dictated phrase phir se likhe |
| last line hatao | Supported editor me verified line delete kare |
| cancel karo | Pending typing cancel kare |
| send karo / sab mita do | Recording rukegi. 15 seconds me mic bar par Press Enter ya Clear all click karne se hi action hoga. Enter chat me message bhej sakta hai. Esc ya Cancel se action rok dein. |

**Pause button** se mic stream open rehti hai aur nayi audio discard hoti hai. **Thoda ruko** pehchanne ke baad resume sunne ke liye sirf loaded local model use hota hai. Pehle se bheji hui audio online process ho sakti hai. Agar model load nahi hai ya awaaz se resume na ho to **Resume** click karein. Mic band karne ke liye Finish ya Cancel use karein. Ctrl+Shift+P se privacy lock lagta hai.

**Fast Offline** ke liye faster-whisper model pehli baar download ho sakta hai. Roman Hindi ki offline spelling approximate hai. Clean (Smart) mode API key ke saath Gemini ka use karta hai. Long recording me internet ya model slow ho to final result me delay ho sakta hai.

Typing Windows Unicode input use karti hai aur clipboard replace nahi karti. Window ya focused control change hone par aur mic bar ke bahar click karne par pending typing cancel hoti hai. Kuch browser fields ek hi Windows control use karte hain. Typing ke dauran Tab se fields na badlein. Password fields, elevated apps aur custom editors me typing ya edits reliable nahi hain. New line Shift+Enter bhejti hai, jiska result app par depend karta hai.

## PC Control 2.6.0

Settings → PC & Typing mein **Enable Basic PC Control** check karein. Pehle chat mein try karein. Voice ke liye mic aur speech recognition chahiye. Voice ka final result chat ya pet ke bubble mein dekhein.

| Kaam | Kya likhein ya bolein |
| --- | --- |
| App kholna | `Chrome kholo` ya `Notepad kholo` |
| Window chhoti ya badi karna | `Chrome minimize karo` ya `Chrome ko maximize kar do` |
| Window switch | `Chrome ko saamne lao` ya `pichhli window par jao` |
| Ek window band karna | `Chrome band karo` ya `sirf ye window band karo` |
| Browser | `new tab`, `current tab band karo`, `back` |
| Typing | Notepad mein cursor rakhein. Chat mein `Type Hello Bhai!` likhein. Target aur text padhkar Yes dabayein. |
| Editing | `copy karo`, `paste karo`, `select all`, `last word delete karo`, `new line`, `undo karo`, `save karo` |
| File dhoondhna | `Downloads mein resume kholo`, `Desktop mein report file dhundo` ya `find file invoice` |
| Volume aur screen | `volume 35%`, `mute`, `unmute`, `brightness 65%` |
| PC status | `battery kitni hai` |
| Clipboard | `clipboard me kya hai` ya `clipboard clear karo` |

### Confirmation aur privacy

- Ek naam ki kai windows milne par list se ek choose karein. `Chrome ki saari windows band karo` alag command hai. Pet titles dikhakar poochta hai aur maximum 3 windows tak close request bhejta hai. Save prompt aane par khud decide karein.
- Wi-Fi ya Bluetooth off, shutdown, restart, sleep, lock, screenshot aur clipboard ke liye pehle confirmation aata hai. Clipboard preview local dialog mein dikhta hai. Galat target ya message dikhe to No dabayein.
- Mouse movement, scrolling aur clicks confirmation ke saath available hain. File move aur rename band hain. Folder banana aur supported files copy karna confirmation ke saath available hai.
- Automatic AI learning aur purane learned commands ka replay band hai. Purani learned_commands.json delete nahi hoti. Aapke khud banaye routines available hain.
- **Ask Gemini to suggest actions** default off hai. On karne par unclear PC request ka text Gemini ko ja sakta hai. Window titles planner ko nahi bheje jaate. Har proposed action ke liye approval chahiye. Normal Gemini chat, Live voice, dictation aur screen sharing ki settings alag hain. Unrecognized text normal chat mein ja sakta hai. Secrets share na karein.
- PC screenshot command confirmation ke baad privacy settings follow karti hai. PNG Pictures/Screenshots mein save ho sakti hai. Attach screen ka review alag hai.

### Daily use ki limits

- Type command mein jo text pet tak pahunchta hai, uska case, punctuation aur beech ke spaces preserve hote hain. Mic galat sun sakta hai. Confirm karne se pehle text check karein. Native Windows Edit/RichEdit fields, jaise Notepad, sabse reliable hain. Custom editors, browser fields aur password fields mein pet input rok sakta hai. Voice Typing ka alag shortcut upar diya hai.
- File search supported documents, photos aur media ke liye hai. Folder ka naam dene par search us folder aur ek level neeche tak hoti hai. Bina folder naam ke local Downloads, Desktop, Documents, Pictures, Music aur Videos check hote hain. Redirected OneDrive folders alag ho sakte hain. List mein exact path check karke confirm karein.
- “Shortcut sent” ya “request sent” ka matlab Windows ko request mili ya bheji gayi. Save, page load aur playback ka result target app mein check karein. Brightness ke liye WMI support chahiye.
- Pet ek baar mein 3 PC actions tak leta hai. Cancel ya fail par aage ke steps rukte hain. Pehle complete hue actions undo nahi hote. Ek hi command turant repeat hone par skip ho sakti hai.

### Routine kaise banayein

Settings → PC & Typing mein Voice & chat routines box mein ek line par ek routine likhein aur Save Changes dabayein.

```text
coding mode = VS Code kholo aur Chrome mein GitHub kholo aur volume 30%
study mode = volume 20% aur 25 minute ka timer laga do
```

Purana 4 ya zyada steps wala routine do chhote routines mein baant lein. Ek routine ke andar doosra routine na rakhein.

## Updated Basic PC Control (Windows)

Settings > PC & Typing mein Basic PC Control on rakhein. Pehle chat mein
commands check karein, phir voice se wahi commands bol sakte hain.

- "Installed apps dikhao" se searchable list khulegi. "Refresh apps" se turant rescan hoga.
- "Photoshop installed hai kya?" aur "Running apps dikhao" alag checks hain.
- "Photoshop kholo", "Photoshop minimize karo", "Wapas bada kar do",
  "Photoshop maximize karo", "Photoshop par jao", "Photoshop band karo".
- "Sab minimize kar do" Windows ka Win+M shortcut bhejta hai.

Pet Start Menu, Desktop shortcuts, registered App Paths aur Windows AppsFolder
ko locally check karta hai. PC control on aur unlocked ho to har 5 minute
mein list refresh hoti hai. Discovered app kholne se pehle naam aur path
check karein. Close confirmation ke baad bhi save prompt aa sakta hai.
Pet force-kill nahi karta. Tray-only apps, protected windows, portable apps,
shared launchers aur kuch Store apps detect ya control nahi ho sakte.
Portable app ke liye uski EXE ka Desktop shortcut bana kar "Refresh apps" bolein.

## Auto-Ghost Mode in 2.9.1

When enabled, the pet hides completely during foreground fullscreen games and videos. Exit fullscreen or switch to a normal window to restore it. A manually hidden pet stays hidden. Detection checks monitor coverage every 300 ms, including other fullscreen apps.

2.9.3: After confirmation, voice and chat screenshots hide the pet, bubble and chat window. Only previously visible windows return after capture.

## Clean uninstall

Quit the pet first. See [cleanup instructions](README.md#clean-uninstall-in-v311) before uninstalling or running Remove-Local-Data.bat.
