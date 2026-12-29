# Desktop AI Pet v4.0.1 • Windows x64

## ZIP se setup

1. Purane pet ko tray menu se **Quit** karein. Downloaded ZIP ko ek naye writable folder mein **Extract All** karein.
2. 64-bit Python 3.11 aur Python launcher chahiye. **Setup-and-Check.bat** chalayein. Internet se dependencies install hongi aur tests chalenge.
3. **Start-Pet.bat** chalayein. Setup wizard mein apni Gemini API key enter karein. Key local Windows profile mein save hoti hai. ZIP mein koi key included nahi hai.
4. Pet par click karein ya **Ctrl+Shift+V** dabayein. **Listening** aane ke baad bolein. Right-click se chat aur mic signal levels dikhenge. Wahi shortcut active voice ko stop karta hai.
5. **Ctrl+Shift+P** privacy lock toggle karta hai. **Ctrl+Shift+H** sirf pet ki visibility badalta hai. Settings kholne, conversation clear karne aur Quit karne par voice session stop hota hai.

## Mic tuning

- General & Voice mein pause ka default 320 ms hai. Bolte waqt thoda rukte hain to **650–800 ms** try karein. Local detector aur Gemini ko same pause milta hai. Server ka actual reply time network aur model par depend karta hai.
- Mic & Audio mein Windows default ya specific input select karein. Same naam ke devices par input number check karein. USB reconnect ke baad numbering badle to device dobara select karein.
- Auto profile aur 135% se start karein. Dheemi voice ke liye 180% compare karein. Headphones profile sirf headphones ke saath use karein. Low CPU par speaker interruption aur local speech-end detection disabled hain.
- Continuous mode default hai. Ek jawab ke baad band karne ke liye General & Voice mein **Turn mic off automatically after one reply** check karein.
- Full duplex aur barge-in naye profiles mein ON hain. Pet ke reply ke dauran bhi processed room audio Gemini ko ja sakta hai. Sirf interrupt hone par buffered voice bhejne ke liye Full duplex OFF karein. Reply ke dauran voice rokne ke liye Allow voice interrupt OFF karein.
- Default Shift + Drag se highlight image Gemini ko jaati hai. Mic pehle OFF tha to answer ke liye OFF rahega. Settings → Shortcuts mein **Open mic after highlighting** opt-in aur **Underline Trigger → Disabled** available hain. Pehle se active mic par image bhejte waqt 3 seconds tak ke recent packets buffer ho sakte hain.

## Agar awaaz na aaye

- **No input** ka matlab lagataar digital zeros hain. Windows input meter, physical mute aur desktop microphone access check karein. Input aur Filtered dBFS mein -96 digital silence ke paas hai. Drops badh rahe hain to system load aur USB connection check karein.
- **Opening mic** ya **Reopening mic** ke dauran bolna shuru na karein. Error par device selection, speaker aur Windows-Diagnostics.bat check karein.
- Connection fail par chat mein error dekhein. Live voice internet aur valid Gemini access par depend karti hai. Check-Voice-Delay.bat cloud voice chalaata hai.

Source ZIP ke saath installer included nahi hai. Optional installer build ka naam `DesktopPetAI-v4.0.1-Setup-x64.exe` hai.
