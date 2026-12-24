# Desktop AI Pet v3.1.2 for Windows

Chotu ek floating desktop companion hai. Aap isse Hindi, Hinglish ya English mein baat kar sakte hain, PC commands de sakte hain aur ChatGPT ya Gemini ki ek selected conversation mein follow-up messages schedule kar sakte hain.

[Windows setup](START-HERE.md) | [Browser pairing and voice commands](AUTOMATION.md) | [Test coverage](TEST-NOTES.txt)

## Release fixes

Settings labels wrap on smaller screens. Rapid screenshots use unique names. Browser bridge tests request a free local port. The standard YouTube command opens the website even with the app installed.

## Pehli baar kaise chalayein

1. Purana pet tray se quit karein. ZIP ko naye folder mein extract karein.
2. Windows par Python 3.11 ke saath **Setup-and-Check.bat** chalayein. Pehli baar packages download karne ke liye internet chahiye.
3. **Start-Pet.bat** chalayein. Pet chat mein `/version` aur `/features` try karein. Ye dono local commands hain.
4. AI chat aur voice ke liye **Settings** mein Gemini API key set karein. Mouse aur keyboard commands ke liye **PC Control** ON rakhein.
5. Sirf browser follow-ups ke liye neeche diya extension setup bhi karein.

## Clean uninstall in v3.1.2

**Pehle tray se Quit karein.** Is Windows account mein pet ki sabhi copies ek hi profile share karti hain. Cleanup se saved API key, memory, tasks, reminders, notes, shortcuts, preferences, imported skins, local models, app cache aur startup entry permanently hatenge. Agar kuch rakhna hai to uninstall se pehle backup lein.

- **Installed app** — Use Windows Settings > Apps > Installed apps > DesktopPetAI > Uninstall with a build made from this version. Confirm deletion. If cleanup fails, close the pet and any open model files, then retry. An older installed uninstaller does not gain this feature by extracting the new ZIP.
- **Source ZIP** — Double-click `Remove-Local-Data.bat` in the extracted folder and confirm. It uses the local environment created by Setup-and-Check.bat. Once cleanup succeeds, you may remove the extracted project folder and its virtual environment. Deleting the ZIP alone does not run cleanup.
- **Fresh start** — Launch again to see the first-run wizard. The app does not clear Windows environment variables such as `GEMINI_API_KEY` or `GOOGLE_API_KEY`. A key set there can still be used. Removing a saved key does not revoke it at Google.
- **Kept separately** — Personal screenshots, original artwork, unknown files, shared caches, older orphaned files in shared temporary folders, browser extension installation, provider accounts and online chats are outside cleanup. Uninstall the unpacked extension separately in Chrome or Edge. Session pairing lives in memory and ends when the pet quits. This is normal file deletion, not forensic erasure.

## Voice shortcuts in v3.1.2

**Pehla try** — Notepad mein cursor rakhein. Configured wake word bolkar ya `Ctrl+Shift+V` se voice session start karein. Phir bolein **Chotu, voice typing shuru karo**. Mic bar aane ke baad apna text bolein. Finish karne ke liye alag se **Typing band karo** bolein.

| Default shortcut | Voice mein kya bolein | Kya hoga |
| --- | --- | --- |
| `Ctrl+Shift+Space` | `Voice typing shuru karo` ya `Start dictation` | Focused external field mein hands-free dictation start hoti hai. Voice start ke liye key hold karne ki zaroorat nahi hai. |
| `Ctrl+Shift+H` | `Gayab ho jao` / `Wapas aao` | Pet hide ya show hoga. Fullscreen Auto-Ghost active ho to fullscreen se nikalne par pet dikhega. |
| `Ctrl+Shift+V` | Configured wake word / `Voice chat band karo` | Wake word listening enabled ho to voice session start hoga. Band karne ka command normal voice mein bolein. |
| `Ctrl+Shift+P` | `Privacy lock lagao` | Mic, screen access aur pending queue lock/stop hote hain. Unlock ke liye tray mein Resume chunein. |
| Shift + drag | `Screen area select karo` | Selection tool khulega. Mouse se area mark karein, preview check karke approve karein. Gemini key aur Balanced, Full Screen ya Selected Area Only mode chahiye. |

**Mic kab sunta hai?** Wake word ke liye matching model aur enabled listening chahiye. Default pet name Chotu hai. Sirf naam badalne se wake word nahi badalta. Agar mic listening off hai to tray ya shortcut se voice start karein. Gemini Live mein command reply ke end par process hoti hai. Offline voice routing ko enabled local speech model aur sahi transcription chahiye. Online fallback alone may answer without running a local command.

**Voice typing ke dauran** `Thoda ruko`, `Resume typing`, `Nayi line`, `Naya paragraph`, `Galti ho gayi` aur `Voice typing band karo` try karein. Voice resume ke liye local model chahiye. Pause button use kiya ho to button se resume karein. Dictation ke dauran normal PC commands text ban sakte hain. Pehle typing finish karein. Focus badalne par typing cancel ho sakti hai. Pet chat mein `Start voice typing` likhne par chat hide hogi aur field select karne ke liye 3 seconds milenge.

### Settings, reminders aur pet controls

| Kaam | Example |
| --- | --- |
| Pet ki settings | `Apni settings kholo` ya `Open pet settings`. Sirf `Settings kholo` Windows Settings ke liye hai. |
| Settings pages | `Open model settings`, `Open wake word settings`, `Open smart settings`, `Open memory settings`, `Open privacy settings` |
| Baaki pages | `Open character settings`, `Open habits`, `Open reminder manager`, `Open voice typing settings`, `Open shortcuts`, `Open audio settings` |
| Chat dikhao ya band karo | `Pet chat kholo` / `Pet chat band karo` |
| Reminder list aur calendar | `Reminders dikhao` list ke liye. `Reminder manager kholo` Friendship page ke liye. |
| Naya reminder | `10 min baad pani pine ko bolna` ya `Roz shaam 7 baje Walk yaad dilana` |
| Timer aur tasks | `Paanch minute ka timer lagao`, `Timer pause`, `Timer resume`, `Timer cancel`, `Aaj kya karna hai` |
| Focus | `Focus mode shuru karo` 25 minutes ke liye. `Focus mode 45 minutes` ya `Stop focus mode` bhi bol sakte hain. Range 1–180 minutes hai. |
| Alerts aur plans | `Toggle DND`, `Buddy kholo` |
| Character | `Apna character change karo` next skin ke liye. Specific skin ke liye `Skin Panda`, `Skin Mochi` ya `Skin Robo`. |
| Size | `Pet bada karo`, `Pet chhota karo` ya `Pet size 160`. Range 100–220 pixels hai. |

### Custom shortcut ko naam se chalao

1. Settings > Shortcuts mein keys record karein aur command choose karein. Optional voice name mein `Study time` likhein. **Add** aur **Save Changes** karein.
2. Normal voice session mein bolein `Run shortcut Study time` ya `Shortcut Study time chalao`. Confirmation mein command check karein.
3. Purane shortcuts ke liye naam zaroori nahi hai. `Shortcut 1 chalao` list ki pehli entry hai. `Shortcut Ctrl Alt K` assigned keys ko match karta hai. PC Control ON rakhein. Custom prompt Gemini ko ja sakta hai.

Built-in keys badal di hain to nayi combination bolein, jaise `Shortcut Ctrl Alt H`. Ye feature pet ki configured bindings ke liye hai. Kisi bhi third-party app ka arbitrary key sequence execute nahi hota.

## Pet kya-kya kar sakta hai?

| Feature | Kaam aur example |
| --- | --- |
| Chat aur voice | Questions poochhein, code samjhein, answer ko simple karwayein ya doosra example maangein. Gemini Live aur fallback voice available hain. |
| Voice typing | Focused field mein bolkar likhein. Roman Hindi, punctuation, editing aur hold mode ke options hain. Normal voice session mein PC commands dein. |
| Mouse | Cursor move, left/right/double click, scroll, same-window drag aur accessible button click kar sakte hain. |
| Keyboard | Supported text fields mein type, copy, paste, select all, undo, save, Enter, Tab aur Backspace use kar sakte hain. |
| Windows control | Apps, websites aur folders kholein. Windows focus/minimize/maximize karein, file search ya copy karein aur folder banayein. Custom PC routine mein 3 steps tak hain. |
| Media aur system | Google ya YouTube search, volume, mute, playback, supported brightness controls, battery, CPU, RAM, date, time aur quick math. |
| Screenshot | `Screenshot lo` par confirmation ke baad pet, bubble aur chat hide hote hain. Capture ke baad pehle se visible windows wapas aati hain. |
| Screen help | Attach Screen se window, area ya display review karke Gemini se poochhein. Crop, blur, redact aur blocked-app settings available hain. |
| Fullscreen | Auto-Ghost Mode mein fullscreen game, video ya doosre fullscreen app par pet hide hota hai. Bahar aate hi pehle wali visibility restore hoti hai. |
| Reminders | One-time, daily, weekly, monthly aur yearly reminders, agenda, edit, snooze aur spoken alerts. Try `roz shaam 7 baje Walk yaad dilana`. Pet running rakhein. |
| Daily planning | Tasks, goals, notes, focus timer, study tracking aur water prompts. Try `/task Review code`, `/tasks` aur `/focus 25`. |
| Personal memory | Apni marzi se notes save karein, recent text chat ka recap approve karein aur baad mein continue karein. |
| Pet customization | Skins, custom artwork, size, personality, animations, moods, sleep, friendship XP aur optional wake word. |
| Browser queue | ChatGPT ya Gemini mein har detected reply ke baad agla approved prompt send karein. Ek time par ek conversation aur maximum 10 pending messages. |
| Self-information | `/features` mein registered features aur ON/OFF settings dekhein. `/version` se app version check karein. ON hone par bhi device, permission ya model ki zaroorat ho sakti hai. |

## Voice aur keyboard commands

Pehle Notepad mein empty file kholkar test karein. Target app ko saamne rakhein. Confirmation dialog mein app, title aur command check karein. Galat transcription par **No** dabayein.

| Bolein ya Pet chat mein likhein | Kya hoga |
| --- | --- |
| `Mouse right 100` | Cursor 100 pixels right jayega. |
| `Mouse move 400 300` | Screen coordinates X 400, Y 300 par jayega. |
| `Double click` / `Right click` | Command ke waqt cursor jis point par tha, wahan click karega. |
| `Click button Save` | Ek unique accessible Save button milne par invoke karega. |
| `Neeche scroll karo` / `Drag to 600 350` | Scroll ya same-window drag karega. |
| `Keyboard type Hello` | Supported Windows Edit ya RichEdit field mein text dalega. |
| `Ctrl C` / `Ctrl V` / `Select all` | Copy, paste ya select karega. Paste ke liye supported field chahiye. |
| `Enter dabao` | Confirmation ke baad Enter press karega. Isse form submit ho sakta hai. |

File move aur rename commands disabled hain. Har app ke custom controls supported nahi hain. Password fields aur sensitive windows mein input automation use na karein.

## ChatGPT aur Gemini mein automatic follow-up

1. Chrome mein `chrome://extensions` ya Edge mein `edge://extensions` kholein. **Developer mode** ON karke **Load unpacked** mein ZIP ka `browser-extension` folder select karein.
2. ChatGPT ya Gemini ki saved conversation kholein. Pet mein `/pair` likhein. Temporary code ko us tab ke extension popup mein paste karke **Pair this conversation** dabayein. Code kisi chat mein share na karein.
3. Browser mein apna pehla request bhejein. **Reply generate hote waqt** Pet chat mein ye command dein.

```text
/queue Check the project for bugs || Fix verified bugs || Run tests and summarize failures
```

4. Conversation URL aur saare messages check karke **Yes** karein. Har `||` ek alag message hai. Voice se ek message ke liye bol sakte hain `Next message run tests and summarize failures`.
5. Tab khula rakhein. `/status` se progress dekhein. Cancel karne ke liye `/stop`, **Stop automation** ya `Chotu ruk jao` use karein.

**Reply complete hone ka matlab project successful hona nahi hai.** Extension ko generation aur completion ke visible signals chahiye. Bahut short reply miss ho sakta hai. Draft, manual typing, chat change, network issue ya website layout change par queue wait ya stop kar sakti hai. Send confirm na ho to conversation check karein. Automatic retry nahi hota. Pehle se sent message ko Stop wapas nahi leta. Provider usage limits apply hoti hain.

## Agar kuch kaam na kare

- **Voice missing** — Settings mein mic aur speaker check karein. Pet quit karke `Windows-Diagnostics.bat` chala sakte hain. Offline commands ke liye local speech model chahiye.
- **Screenshot blocked** — Privacy Mode aur blocked apps check karein. Ask Every Time ya Selected Area Only mein Attach Screen use karein.
- **Queue stuck** — Selected tab, current draft aur `/status` check karein. Dobara queue karne se pehle dekhein ki message pehle hi send to nahi hua.
- **Feature missing** — `/features` mein setting dekhein. Extension ka setup aur local AI model setup alag hain.

## Testing and detailed reference

See TEST-NOTES.txt for v3.1.2 test results, including voice routing, the shortcut dialog and simulated browser scenarios. Live account sends, physical input, microphone and installer behaviour remain unverified. 

## Existing settings and defaults

Use Python 3.11 and the Quick Start commands below. Close any older running pet first. Existing preferences in the same Windows account are preserved. Back up `%APPDATA%\DesktopPetAI\settings.json` privately if you want to return to an older version. The source ZIP contains a build script. It does not include a compiled installer.

A fresh profile starts with **Robo**, **Best Friend**, **Hinglish**, **Balanced** screen privacy and friendship XP enabled. Personalized memory, wake word, routine tracking and automated suggestions start off. The existing fullscreen and mood features still inspect foreground context locally when enabled. You can disable those separately under Pet & Smart.

## Companion

Open the tray menu → Companion & skins. Preview the eight animations for Robo, Mochi the cat, Bruno the puppy, Panda, Ghost or Draco the dragon. Choose Best Friend, Professional, Teacher, Funny, Coding Buddy, Motivator or Custom. Save Changes applies your selection to the pet, chat avatar and AI response style. Voice choice stays independent. Custom style instructions are sent to Gemini, so omit secrets.

To import your own art, choose a folder with a unique name and an `idle.webp`. Optional files are `listening.webp`, `thinking.webp`, `speaking.webp`, `dragging.webp`, `sleep.webp`, `coding.webp` and `surprised.webp`. Missing states use idle. Use square WebPs of up to 512 × 512 pixels, 32 frames and 4 MiB each. The app validates and re-encodes them under `%APPDATA%\DesktopPetAI\skins` on import. Select Save Changes to wear the skin.

## Habits & focus

Enable both checkboxes in Settings → Habits for automatic tips. Tracking alone learns routines silently. Every 30 seconds, Windows foreground app, visible title and inactivity inform a local category. The habit log contains only study dates grouped by hour. It never receives keyboard contents, audio or screenshots. Study for at least ten active minutes in an hour on three different days to establish a routine. The app uses a rolling four-week history. Forget learned study hours and Save Changes clears this data. Turning tracking off suspends collection.

Tips include coding help, coding breaks after 90 minutes, a focus suggestion after 30 minutes of YouTube, usual study time, late hours and water reminders. These are estimates based on foreground activity. The default tip window is 09:00–22:00 and the minimum gap is 45 minutes. Extend hours for late-night tips. Settings allow overnight ranges, excluded apps and silent periods. Ignored, private, blocked, fullscreen and idle contexts pause sampling. Do Not Disturb suppresses tips and defers reminders. It does not delete stored hours.

## Friendship, plans and conversation continuity

Use the following typed chat commands. Plans and dated reminders stay local. They work independently of AI memory. Avoid confidential details in local files and notification text.

| Command | What happens |

| --- | --- |

| `/buddy` | Open progress, tasks, goals and reminders. |

| `/task Review code` or `/goal Finish Python basics` | Add a plan. |

| `/tasks` and `/done 1` | List plans, then complete a numbered item. |

| `/remind 2028-05-01 18:30 Practice Python` | Set a future one-time reminder in local time. Edit or delete it in Friendship. |

| `/focus 25`, `/stopfocus` | Start a 1–180 minute timer or cancel it. The timer ends if the app exits. |

| `/dnd` | Toggle Do Not Disturb. |

| `/recap` | Draft a local extract from up to three recent text-only exchanges. Review, edit and save it in Memory. No automatic transcript storage. |

| `/continue` | Send a text-only Gemini request to resume from the enabled, saved recap. |

A saved recap replaces the previous one. Like profile notes, it is stored in plain JSON and shared in regular Gemini requests only with memory enabled. Clear all notes also clears the recap on save. Use named notes such as `/remember Project = Weather app` and `/remember Language = Python` for long-term context. The app must be running to display reminders. Overdue reminders wait for a suitable opportunity.

Each 100 XP earns a level up to 100. The first rewarded action each day earns an extra 20 XP. Successful chat and voice turns earn 10, completed focus sessions 25, tasks 30 and goals 50. Turning friendship off pauses XP and hides the effects. XP never decays. Friends get hearts at 6, special greetings at 16, animated heart showers at 31, a crown at 51 and a sparkling aura at 76.

## Screen privacy

Install the updated requirements before starting. Balanced is the default, including upgrades from the old screen-on setting. Normal clicks, wake words and ordinary chat use no screenshots. Use **Attach screen** for one typed request, a screen quick action, or Shift + drag a rectangle at least 8 pixels wide and high on one display. Shift + drag also starts or continues voice after approval.

| Settings → Privacy | Requested image |

| --- | --- |

| Balanced | Active window for chat and quick actions. Shift + drag captures only the selected rectangle. |

| Ask Every Time | Pick a scope for each screenshot request. |

| Active Window Only | Use the foreground app for every screenshot request. |

| Selected Area Only | Draw the region first, including for chat. |

| Full Screen | Confirm the entire display under your pointer. Shift + drag stays limited to the selected area. |

| Privacy Mode | Block all screenshots. Ordinary voice and typed chat remain available. |

For active-window requests, focus the target app during the three-second countdown. The pet checks visible window bounds, titles and process names before and after capture. It rejects a changed or obscured target and blocked overlaps. Edit the block list with one case-insensitive substring per line. Minimize blocked windows if they prevent capture. Browser privacy detection depends on visible title keywords. Some protected apps, tabs, overlays, banking pages and private windows may escape detection.

**Review every image.** RapidOCR runs locally using models packaged with its Python dependency. It masks matching lines for likely passwords, one-time codes, card numbers, contact details, keys, Aadhaar and PAN. Misses and false positives are possible. If the scan fails, the dialog warns that manual review is needed. Drag over the preview, then choose Crop, Blur or Redact. Use solid Redact for secrets. Click Actual size for details. Check the confirmation box and press Send or cancel. To start over, cancel and select again.

The app uses RAM for capture, OCR and editing. The Attach screen workflow does not save screenshot files, copy images into personal memory, or attach a second unedited crop. The separate local PC screenshot command can save a PNG after confirmation. The reviewed image goes to Gemini with the request and may be retried on a compatible backup model. Image turns are excluded from text request history. A Live session can reference its image until the session ends. Visible replies can contain image details. Cancelling during OCR can leave the local worker finishing its scan. OS paging, other screen recorders and provider retention are outside these controls.

**Pet indicator** — green means screen sharing is off, amber means voice or local wake listening is active, red means an approved image is in use. Red takes priority when voice is also active.

**Ctrl + Shift + P** locks the mic and screen, stops wake listening and cancels open previews and pending image retries. The lock persists in settings. Use the tray menu to resume. The shortcut requires the keyboard listener and may be unavailable on secure desktops or when intercepted. The tray lock is an alternative. Text chat remains usable. Neither lock nor deletion can recall data already sent.

## Personal memory

In **Settings → Memory**, add one note per line and enable **Use saved notes in chat and voice**. Save Changes applies edits. Memory starts off. The pet uses up to 12 explicit notes of 160 characters each. It does not automatically save chats, voice recordings, or screenshots to your profile.

| Typed chat command | Effect |

| --- | --- |

| `/remember Name = Aman` | Saves a preferred name. Reusing the label updates it. |

| `Yaad rakho Learning = Python` | Adds a Hinglish note. |

| `/memory` | Opens the editor to review, edit, disable or clear memory. |

| `/forget 1` | Deletes the first saved line immediately. |

These commands run locally before screen capture or chat generation. Opening Settings may refresh the model list. Enabling memory sends all saved notes with normal Gemini chat and voice requests. Test API and Voice check exclude them. Settings and notes are stored as plain JSON in `%APPDATA%\DesktopPetAI\settings.json`. Do not enter secrets. Anyone using this Windows account can access the same profile. Disabling memory retains the notes locally. Clear all notes and save to delete them. Clearing chat history is separate. Deletion cannot retract previously transmitted requests or erase text already visible in chat.

## Windows CPU and memory

After installing requirements, use either option.

- **Normal use** — Choose **Measure CPU and RAM (60s)** from the system tray menu. Keep using the pet as usual. The results dialog shows average CPU, mean RAM and highest observed RAM. Each run replaces `%APPDATA%\DesktopPetAI\last-benchmark.json`. Try idle first, then repeat with voice or wake word enabled.

- **Repeatable UI test** — Double-click `Benchmark-Windows.bat` or run `python benchmark.py`. It takes about 50 seconds. The JSON report appears beside the script when using the batch file. For a baseline, copy both benchmark files to the extracted v1.1 folder and run them with the same Python environment, display scaling and power plan. The included GitHub Actions build also produces a Windows UI benchmark artifact when run.

Both measure the main process only. 100% CPU means one fully used logical core. Windows Task Manager typically divides by the total number of logical cores. Reported RAM is RSS (working set on Windows). The UI benchmark samples every 200 ms, the normal-use tool every 500 ms. Short peaks may be missed. See [benchmark results](BENCHMARK.md) for the earlier v1.2 measurements. These exclude OCR and preview work.

## Gemini setup and checks

Use Python 3.11 on Windows. Install the updated requirements even if you have used the previous version.

1. Follow Quick Start below. Prefer the `GEMINI_API_KEY` environment variable. A key entered and saved in Settings is stored in plain JSON under `%APPDATA%\DesktopPetAI`. Keep that file private.

2. Open Settings → General & API. Leave the key field after typing to trigger model discovery. The app also checks on opening Settings and on first use. Listings are cached in memory for ten minutes per key. Test API refreshes the list.

3. Choose **Auto** for both models under Voice & Models, or select an available model as your first preference. Save Changes applies your choices and stops any ongoing voice turn.

4. **Test API** sends short prompts, a generated blue image, and silence. This consumes quota and can incur charges. It checks model listing, text generation, color recognition, acceptance of audio and image input, Live audio output and backup models. It uses up to two candidates per check. A listing alone cannot guarantee generation access. This test never captures your microphone or desktop.

5. **Voice check** opens a separate screen. Close any active voice session first. Press Start to share your microphone with Gemini for up to 60 seconds. Ask about the generated card in Hindi, listen for the color blue, then interrupt a counting answer. Indicators show recognized speech, received audio and server-reported interruptions. Judge speaker playback, pronunciation and timing by ear. Stop and close ends the session.

6. To test actual screen context, hide sensitive information, open a harmless sample document and Shift + drag over a word. Ask the pet to read the word. Review the selected rectangle and approve it before asking your question.

## Selection and failover

The client uses Gemini Developer API v1beta and the Google Gen AI SDK. It filters models by supported action and excludes specialized translation, transcription and media endpoints. If the listing omits a model family, it tries documented defaults and checks actual responses. For reference see [Google models](https://ai.google.dev/gemini-api/docs/models), [ListModels](https://ai.google.dev/api/models) and [Live capabilities](https://ai.google.dev/gemini-api/docs/live-guide).

- Runtime requests try up to four candidates. A temporary network or server error gets one retry. Partial streamed text is never replayed. Invalid keys stop retries.

- If Live models are unavailable, the app switches to a single recorded voice turn. Repeat your question when prompted. The audio and any active capture go to Gemini. Edge TTS receives reply text for synthesis, with Windows speech as backup. If playback fails, the generated reply stays in chat. If voice processing fails, chat opens for typing.

- Key, network, billing, and shared quota limits can block every model. Different models may have different prices. No fallback guarantees availability.

## Manual installation in PowerShell

```bash

python -m venv .venv

.venv\Scripts\activate

pip install -r requirements.txt

python -m src.main

```

Right-click the pet (or system tray icon) → **Settings** → paste your **Gemini API Key** from [Google AI Studio](https://aistudio.google.com/apikey) (or set the `GEMINI_API_KEY` environment variable).

## Custom Wake Words ("Hey Chotu" / "Hey Pixel")

Drop any custom `openWakeWord` `.onnx` model file into `assets/wakewords/` (e.g., `assets/wakewords/hey_chotu.onnx`), then select it under **Settings → Wake Word Model** and enable hands-free mode. Built-in models (`hey_jarvis`, `alexa`, `hey_mycroft`) work out of the box.

## Build a Windows installer

The [Windows build workflow](.github/workflows/build-exe.yml) runs tests and builds `DesktopPetAI-Setup.exe`. A manual run uploads the installer as an artifact. A matching version tag also triggers a GitHub Release. Keep the browser extension folder separately for browser pairing.

## Feature discovery for developers

Text chat handles /features and /version locally. Gemini text and voice use the

same inventory when constructing a new system instruction. The inventory sends

boolean preference names and states to Gemini alongside feature descriptions.

Mark a sensitive new dataclass switch with metadata={"private": True} to omit it.

The inventory excludes free text and credentials. Existing memory rules still apply.

When shipping a feature, add a UTF-8 file under assets/features, e.g. calendar.json

containing {"Calendar":"List local events after permission. Requires calendar access."}

Use unique names and trusted app descriptions only. Include requirements, limits,

example commands and any release notes. Only document implemented functionality.

The assets folder is bundled in the Windows build. Rebuild after changes.

No central prompt edit is needed. New boolean AppSettings switches are picked up

automatically. Code without a switch or description cannot be inferred.

Descriptions grant no permissions and do not execute actions.

## Fullscreen detection

When enabled, the pet hides completely during foreground fullscreen games and videos. Exit fullscreen or switch to a normal window to restore it. A manually hidden pet stays hidden. Detection checks monitor coverage every 300 ms, including other fullscreen apps.

