# Desktop AI Pet 3.1.1 | Voice controls and browser queue

## Windows setup

1. Purana pet quit karo. ZIP ko naye folder mein extract karo. Python 3.11 ke saath Setup-and-Check.bat, phir Start-Pet.bat chalao. Details START-HERE.md mein hain.
2. PC Control ON rakho. Pet chat ya normal voice session use karo. Voice typing mode mein commands mat bolo. Local fallback commands need offline voice commands enabled and a working local speech model.
3. Notepad mein empty test file kholo. Target window ko baaki apps ke upar rakho. Pet ka dialog app name, title aur command dikhayega. Galat target ya transcription par No dabao. Long commands ke liye Show Details kholo.

## Commands

| Bolo ya likho | Result |
| --- | --- |
| mouse right 100 | 100 pixels right |
| mouse move 400 300 | Absolute Windows screen coordinates |
| click / double click / right click | Cursor ki original jagah par click |
| click button Save | Unique visible Windows accessibility button, if supported |
| scroll down 3 / neeche scroll karo | Scroll at original pointer location |
| drag to 600 350 | Cursor se destination tak same window mein drag |
| keyboard type Hello there | Focused standard Windows Edit or RichEdit field |
| ctrl c / ctrl v / select all / ctrl z / ctrl s | Copy, paste, select, undo or save |
| enter dabao / press tab / backspace | Confirm before sending a single key |

Point at the target before speaking. Confirm with the keyboard if possible. Moving or covering the target may cancel input. Supported text and paste fields exclude password controls. Avoid sensitive windows. A click, drag or key can change data immediately. Confirm only when you can see the intended target. A successful input event does not prove that the app completed your task. No unrestricted agent controls the desktop.

## ChatGPT / Gemini queue

1. Chrome mein chrome://extensions ya Edge mein edge://extensions kholo. Developer mode ON karke Load unpacked mein isi ZIP ka browser-extension folder select karo. Keep the folder in place.
2. ChatGPT ya Gemini ki saved conversation kholo. New blank chat, desktop client aur temporary chat supported nahi hain. Use a normal text conversation without files.
3. Pet chat mein /pair likho ya tray se Pair browser select karo. Temporary code copy karo. Selected chat tab mein Desktop AI Pet extension kholo, code paste karo, Pair this conversation dabao. Code chat mein mat bhejo.
4. Start a request in that same tab. While the reply is visibly generating, use Pet chat or normal voice. The extension needs to observe the stop control before it can detect completion.

    /queue Check this project for bugs || Fix verified bugs || Run the tests and summarize failures

    Next message run the tests and summarize failures

    Chotu, jab ChatGPT ka kaam khatam ho jaye to ye send kar dena test again

5. Pet mein conversation URL aur exact messages verify karke Yes dabao. This authorizes all listed messages. Up to 10 prompts, 2000 characters each, one selected tab at a time. Use plain text. The separator is two vertical bars. Use /status to check. Keep the tab visible and the PC awake.
6. Stop with /stop, Chotu ruk jao, tray Stop automation, or the extension Stop button. Emergency privacy lock defaults to Ctrl+Shift+P. Stop clears pending messages. An input or send that already started cannot be recalled. Pair again after stopping or refreshing.

## Limits and troubleshooting

The extension watches visible stop, reply, editor and send elements. It waits for stable answer text and an empty composer, inserts one approved message, clicks Send and checks for a new user message. It never retries an uncertain send. It cannot verify project success. Partial output, errors or a manual interruption can look like a completed reply. Do not queue sensitive, destructive or payment instructions. Normal provider usage limits apply.

If the UI changes, a short reply is missed, a dialog appears or a draft exists, the queue may wait or stop. Check the conversation before restarting. A draft may remain if sending is interrupted. Manual typing during a queue, changing chat, a 45-second connection gap or a one-hour queue timeout can cancel it. The pet must stay running. The tray and pet chat show local status. The extension shows a brief notice on verified sends.

The extension runs on the selected tab via activeTab and scripting. It uses a local bridge at 127.0.0.1 port 49736 started by pairing. The bridge handles the conversation URL, temporary session information and approved prompts in memory. It does not receive answer text. No browser password is required by the pet. Voice recognition and browser messages still use their respective configured services. Quit the pet to close the bridge.
