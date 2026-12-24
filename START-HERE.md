# Desktop AI Pet — improved manual voice

## Shuru kaise karein
1. Purana pet tray menu se Quit karein. ZIP ko naya folder bana kar extract karein.
2. Python 3.11 installed hona chahiye. Pehli baar Setup-and-Check.bat chalayein.
3. Start-Pet.bat kholein. Settings mein apni Gemini API key daalein.
4. Ctrl+Shift+V dabayein ya pet par LEFT-click karein. "Mic ON — boliye" aane par bolein.
5. Dobara shortcut/click = voice band. Default: lagatar conversation; ek jawab ke baad mic OFF nahi hota.

Startup par mic OFF rehta hai. Koi wake word/background wake listener nahi hai.
Live connection ke dauran pehle Connecting dikhega; Listening aane par recording shuru hoti hai.
Reply playback ke dauran echo guard mic audio ko cloud bhejne se rokta hai;
reply khatam hone par listening resume hoti hai. Silence/inactivity par automatic OFF disabled hai.
Mic/voice session shortcut ya pet click se band karein. Privacy lock, Quit,
Settings kholne ya device/network/API error par bhi voice band ho sakti hai.

## Controls
- Ctrl+Shift+V: mic/voice ON-OFF (Settings mein badal sakte hain).
- Ctrl+Shift+H: pet show/hide.
- Ctrl+Shift+P: mic/screen privacy lock/unlock.
- Pet RIGHT-click: text chat. Pet drag karne se voice start nahi hoti.
- Settings khulne par voice band aur shortcuts pause rehte hain.
- Shortcut kisi doosre app mein busy ho to warning aayegi; pet click use karein ya shortcut badlein.

## Mic aur echo
Settings > Mic / Audio Quality mein sahi microphone select karein.
Auto profile se shuru karein. Fan/traffic ke liye Noisy Room select kar sakte hain.
"Calibrate • quiet 2s" par click karke 2 second chup rahein, phir Save karein.
"Record • speak 4s" aur original/cleaned playback se locally compare karein.
Test audio memory mein rehta hai; test recordings cloud par nahi bheji jaati.
Input select badalne par calibration reset hoti hai.

Speaker use karte waqt "Bolkar interrupt karein" OFF rakhein (default).
Isse pet ki apni awaaz dobara question bankar trigger hone ka risk kam hota hai.
Headphones par chahein to interrupt option ON karein; shortcut/click se stop hamesha available hai.
Mic sensitivity, speaking speed, volume aur voice EQ bhi available hain.

## Hindi-Hinglish aur speed
Language default Hinglish hai. Mixed Hindi/English aur Indian accent samajhne ke liye
instructions improve ki hain; unclear words par chhota clarification poochhne ko kaha hai.
Replies default short aur direct hain. Text Roman Hinglish mein aata hai unless requested otherwise.
Bolne ke baad wait default 650 ms hai (fallback pehle 1.25s tak wait karta tha).
Agar sentence beech mein cut ho, wait ko 900-1100 ms kar dein.
Live voice preferred hai; Live unavailable ho to existing fallback voice try hoti hai.
Continuous conversation ab default hai: "Ek jawab ke baad mic OFF" unchecked rehta hai.
Purane ZIP ki settings bhi ek baar continuous default par upgrade hoti hain.
Session sirf shortcut/click se start hoga. One-turn mode chahein to checkbox ON kar sakte hain.

## Kya badla
- Windows global shortcuts connected; held key repeated toggles nahi karega.
- Audio-quality panel, calibration, device selection aur sample comparison restored.
- Speaker-safe default echo guard; muted frames ke dauran silence packets; noise estimator protected.
- Reply ke baad mic listening resume; Live aur fallback mein continuous conversation default.
- Live inactivity aur fallback silence timeout default mein disabled; manual OFF par device release.
- Stop/lock ke baad delayed fallback callback mic dobara start nahi karta.
- Purane profile ko ek baar safe voice defaults par migrate kiya jata hai.
- Wake-word guidance/assets removed. PC control/dictation/reminders remain absent.
- Setup/diagnostic scripts ab sirf included tests chalate hain.

Real quality mic, room, internet aur Gemini availability par depend karti hai.
9/10 ya fixed response-time guarantee nahi hai. Automated checks pass hue hain;
actual microphone, speaker feedback aur live API latency is environment mein test nahi ki gayi.
API key bundled nahi hai. Voice questions cloud service ko jaate hain.
