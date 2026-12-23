# Desktop AI Pet 2.4.1 • Windows

Purana pet band karein. ZIP extract karein. Jis folder me requirements.txt hai, usme PowerShell kholkar ye commands chalayein. Python 3.11 aur pehli baar packages download karne ke liye internet chahiye.

```powershell
py -3.11 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe -m src.main
```

Agar aap existing virtual environment use karte hain, usme updated requirements install karein. Windows volume ke liye pycaw add hua hai. Next time sirf last command chalani hai.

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

## Voice typing

1. Settings → PC & Typing me Enable Voice Typing aur Continuous Multi-Sentence Dictation on rakhein. Save Changes dabayein.
2. Notepad me click karein. Ctrl+Shift+Space ek baar dabakar keys chhod dein. Mic bar dikhne par bolna shuru karein.
3. Chhote pause ke baad text cursor par aata hai. Agla sentence bol sakte hain. Local Whisper model load ho to lambi speech ka temporary preview mic bar me dikhta hai. Final text phrase by phrase insert hota hai.
4. Phir Ctrl+Shift+Space dabakar saari keys chhod dein ya **Finish** dabayein. Last phrase process hone tak focus usi box me rakhein. **Esc / Cancel** pending text discard karta hai. Pehle se type kiya text wahi rahega.
5. Agar hold karke bolna hai to **Push-to-talk** on karein. Shortcut hold karein, bolein, phir keys chhod dein. Is mode me release ke baad text insert hota hai. Shortcut Settings → Shortcuts me badal sakte hain.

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
| send karo | Enter key, chat me message send ho sakta hai |

**Pause button** par mic stream open rehti hai lekin nayi audio discard hoti hai. **Voice pause** me resume command sunne ke liye speech recognition chalu rehta hai. Online mode me is dauran audio Gemini ko ja sakta hai. Mic band karne ke liye Finish ya Cancel use karein. Ctrl+Shift+P se privacy lock lagta hai.

**Fast Offline** ke liye faster-whisper model pehli baar download ho sakta hai. Roman Hindi ki offline spelling approximate hai. Clean (Smart) mode API key ke saath Gemini ka use karta hai. Long recording me internet ya model slow ho to final result me delay ho sakta hai.

Typing Windows Unicode input use karti hai aur clipboard replace nahi karti. Window ya focused control change hone par aur mic bar ke bahar click karne par pending typing cancel hoti hai. Kuch browser fields ek hi Windows control use karte hain. Typing ke dauran Tab se fields na badlein. Password fields, elevated apps aur custom editors me typing ya edits reliable nahi hain. New line Shift+Enter bhejti hai, jiska result app par depend karta hai.

## Routine kaise banayein

Settings → PC & Typing → Enable Basic PC Control select karein. Voice & chat routines box me ek line par ek routine likhein. Save Changes dabayein.

```text
coding mode = VS Code kholo aur Chrome mein GitHub kholo aur brightness 60% aur volume 30%
study mode = volume 20% aur 25 minute ka timer laga do
```

Chat ya voice me "coding mode" bol sakte hain. Pehle chat se try karein. Offline voice ke liye local speech model setup hona chahiye. Gemini Live me pet turn complete hone ka wait karta hai. Final PC results chat me dekhein. Local parser ek sequence me 8 tak commands samajhta hai. AI planner ki limit 4 hai. Routine me doosre routine ka naam use na karein.

## Commands

| Command | Kya hoga |
| --- | --- |
| volume 35% karo | Default audio device ka level set aur check hoga. Mute alag setting hai. |
| mute / unmute | Har command apni requested state set karegi. |
| brightness 65% | WMI supported display par brightness set aur check hogi. |
| move mouse to 500 350 | Windows screen coordinates par cursor move hoga. |
| scroll down 4 / scroll up | Mouse wheel input jayega. |
| click / right click / double click | Confirmation se pehle cursor jis point par tha, wahin click hoga. |
| buttons dikhao | Sabse aage wali external window ke 40 tak accessible buttons local Windows UI Automation se milenge. |
| click Save | Confirmation ke baad ek unique, enabled Save button ko invoke karega. |
| create folder Notes in Documents | Documents me Notes folder banega. |
| copy Downloads/report.pdf to Documents/Notes | File ki copy banegi. |
| rename Downloads/report.pdf to final.pdf | Usi folder me naam badlega. |
| move Downloads/final.pdf to Documents | File Documents me jayegi. |

File changes se pehle confirmation aata hai. Supported folders Downloads, Documents, Desktop, Pictures, Music aur Videos hain. Source file directly in folders me honi chahiye. Destination me ek subfolder bhi use kar sakte hain. Common documents, photos, audio aur videos supported hain. Existing file replace, delete, shortcut, junction aur extension change allowed nahi hain.

## Results aur limits

- Negation aur questions ke common phrases jaise “screenshot mat lena” aur “volume kam kaise karu” filter hote hain. Speech recognition galat sun sakti hai.
- Failure ya cancellation par remaining commands skip hoti hain. Pehle complete hue actions undo nahi hote. Sirf exact volume aur brightness fail hone par ek retry hota hai.
- App window detect hone ka matlab app ka content ready hona nahi hai. Website, media, mouse aur button requests ka final effect app par depend karta hai. Custom drawn buttons ya duplicate labels par named click kaam nahi karega.
- Privacy Mode me button lookup aur screenshot command disabled hain. PC screenshot command confirmation ke baad privacy rules aur blocked apps check karti hai. Balanced aur Active Window Only me active window save hoti hai. Full Screen me display save hota hai. Ask Every Time aur Selected Area Only me Attach screen use karein. PNG Pictures/Screenshots me save hoti hai. Attach screen ka review flow alag hai.
- Agar brightness supported nahi hai to routine se brightness step hata dein. Agar PC control band karna hai to Settings → PC & Typing me checkbox clear karein.

