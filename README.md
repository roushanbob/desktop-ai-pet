# Desktop AI Pet v2.0 for Windows

## Start here

Use Python 3.11 and the Quick Start commands below. Close any older running pet first. Existing preferences in the same Windows account are preserved. Back up `%APPDATA%\DesktopPetAI\settings.json` privately if you want to return to an older version. The source ZIP has no new installer, updater or Windows startup registration.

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

The app uses RAM for capture, OCR and editing. It does not save screenshot files, copy images into personal memory, or attach a second unedited crop. The reviewed image goes to Gemini with the request and may be retried on a compatible backup model. Image turns are excluded from text request history. A Live session can reference its image until the session ends. Visible replies can contain image details. Cancelling during OCR can leave the local worker finishing its scan. OS paging, other screen recorders and provider retention are outside these controls.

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

## Quick Start (Local Run on Windows)

```bash
python -m venv .venv
.venv\Scripts\activate
pip install -r requirements.txt
python -m src.main
```

Right-click the pet (or system tray icon) → **Settings** → paste your **Gemini API Key** from [Google AI Studio](https://aistudio.google.com/apikey) (or set the `GEMINI_API_KEY` environment variable).

## Custom Wake Words ("Hey Chotu" / "Hey Pixel")

Drop any custom `openWakeWord` `.onnx` model file into `assets/wakewords/` (e.g., `assets/wakewords/hey_chotu.onnx`), then select it under **Settings → Wake Word Model** and enable hands-free mode. Built-in models (`hey_jarvis`, `alexa`, `hey_mycroft`) work out of the box.

## Automated Windows `.exe` Build (GitHub Actions)

1. Push this repository to GitHub.
2. Either run **Actions → Build Windows DesktopPetAI (.exe) → Run workflow**, or push a version tag:
   ```bash
   git tag v2.0.0
   git push origin v2.0.0
   ```
3. GitHub's `windows-latest` runner runs `pytest`, builds a standalone `DesktopPetAI.exe` with PyInstaller, uploads it as a workflow artifact, and publishes it to **GitHub Releases**.
