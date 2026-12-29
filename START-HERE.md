# Desktop AI Pet v4.2.0 • Windows x64

## Windows installer

[GitHub release](https://github.com/roushanbob/desktop-ai-pet/releases/tag/v4.2.0) se `DesktopPetAI-v4.2.0-Setup-x64.exe` download karo. Purane pet ko tray se Quit karo aur setup chalao. Python installer mein included hai. Gemini ke liye apni API key chahiye.

## Settings → Pet

- **Balanced** default hai. Voice pehli baar use karte waqt engine load hone mein kuch seconds lag sakte hain. Agar voice bahut use karte ho toh **Keep voice ready** on karo. Isse startup par extra RAM lagegi.
- **Gaming** full-screen apps mein pet chhupata hai aur animation ki frequency kam karta hai. Fullscreen app band karne par pet wapas aata hai agar aapne manually hide nahi kiya tha.
- **Battery Saver** animation aur foreground checks aur dheere chalata hai. Ye manual mode hai.
- Dono modes mein voice on demand rahegi. Pehle se chal raha mic hide karne se band nahi hota. Uske liye Ctrl+Shift+V ya Privacy Lock use karo.
- Screenshot ke sensitive text ka scan local worker mein hota hai. Aakhri scan ke 25 seconds baad worker band hota hai. Agle scan mein model dobara load ho sakta hai. Preview approve karne se pehle khud bhi check karo.

## Source ZIP ka setup

1. Purane pet ko tray se **Quit** karo. ZIP ko ek naye folder mein **Extract All** karo. Purani files ke upar copy mat karo.
2. Python **3.11 x64** aur Python launcher (`py`) chahiye. Agar missing hain, [Python for Windows](https://www.python.org/downloads/windows/) se install karo.
3. **Setup-and-Check.bat** chalao. Pehli baar internet chahiye. Script isi folder mein .venv bana kar dependencies aur tests chalati hai.
4. Checks pass hone par **Start-Pet.bat** chalao. Aage se sirf isi launcher ki zarurat hai.
5. Wizard ya **Settings → General & Voice** mein Gemini API key daalo. [Google AI Studio](https://aistudio.google.com/apikey) se key mil sakti hai. Internet, model access aur available quota Gemini chat aur voice ke liye chahiye.
6. **Settings → Gemini → Test API** optional hai. Ye sample prompts, blue test image aur silence se network check karta hai aur API quota use kar sakta hai. Aapki screen, microphone aur chat history is test mein use nahi hoti.

Is ZIP mein Python source aur Windows launchers hain. Optional installer build ka naam `DesktopPetAI-v4.2.0-Setup-x64.exe` hai. Normal setup ke liye EXE ki zarurat nahi hai.

## Roz ka use

| Action | Default shortcut |
|---|---|
| Mic start ya stop | Pet par left-click ya Ctrl+Shift+V |
| Chat | Pet par right-click |
| Hide ya show | Ctrl+Shift+H |
| Mic aur screen privacy lock | Ctrl+Shift+P |
| Highlight | Shift + Drag ya Ctrl+Shift+S |

- Mic start hone par **Listening** ka wait karo. **No input** dikhe toh Windows mic access, mute aur selected device check karo. Ek reply ke baad mic band karne ka option General & Voice mein hai.
- Laptop speaker par **Auto** ya **Noisy Room** try karo. Headphones ke saath **Headphones** select karo. Full duplex isi mode mein active hota hai. Agar pet pause par jaldi jawab de raha ho toh 320 ms se 500–800 ms try karo.
- **Mic & Audio** mein mic, room, sensitivity, EQ, reply speed, volume aur speech detection badal sakte ho. **Pet** tab mein fullscreen auto-hide, moods aur Windows startup milenge.
- **Windows-Diagnostics.bat** dependencies, audio formats aur offline tests check karta hai. **Check-Voice-Delay.bat** se normal Live session ke timings milte hain. Is mode ki baatcheet Gemini ko jaati hai.

## Privacy aur existing data

- Purana profile `%APPDATA%\DesktopPetAI` mein reuse hota hai. Agar old key settings mein plain text mein thi toh naya version use Windows account protection ke saath save karta hai. Older builds is nayi key ko read nahi karte. Old aur new apps ko ek saath mat chalao. Backup files ya key share mat karo.
- New profiles mein **Quick Controls off** hain. Enable karne par Wi-Fi, Bluetooth, brightness, volume aur YouTube control available hain. Existing preferences preserve hoti hain.
- Highlight preview default se on hai. Close-up ho toh usi ka preview milega. Edited image ko check karke approve karo. Preview off karne par poore monitor ka screenshot aur zoomed crop bina review ja sakte hain. Highlight se mic default mein off hi rehta hai agar pehle off tha.
- Live **Screen Vision** on karne se confirmation ke baad poore display ki images bina har frame ke preview ke jaati hain. Screen sharing rokne ke liye Privacy Mode use karo. Pet ko hide karne se voice band nahi hoti.
- Local memory on hone par chats is PC par save hoti hain aur relevant context Gemini ko ja sakta hai. Clear se chat history delete hoti hai. Profile facts alag se Memory & Profile mein manage karo. **Remove-Local-Data.bat** shared profile aur reminders bhi delete karta hai.
