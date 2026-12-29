# Desktop AI Pet v4.0.1

Windows x64 desktop companion with Gemini Live voice, chat, screen explanations, reminders, local memory and custom pet skins.

Read [START-HERE.md](START-HERE.md) for setup in Hinglish and [release notes](RELEASE-NOTES-v4.0.1.md) for the microphone changes. Extract into a new folder, run Setup-and-Check.bat with Python 3.11 x64, then Start-Pet.bat. Optional installer builds use `DesktopPetAI-v4.0.1-Setup-x64.exe`.

## What leaves the computer

Local voice warm-up opens no streams. A Live conversation sends processed audio to Gemini, including during playback when full duplex is active. The app sends screenshots for direct highlights and enabled screen sharing. The default Shift + Drag gesture can share an image without opening the mic. Change it in Shortcuts. Cloud chat and online reminders need connectivity. Reminder speech may use Edge TTS. Memory can store transcripts locally. Keep your profile and key private.

## Voice pipeline

PortAudio capture prefers Windows WASAPI, then uses supported native formats with SoXR conversion to 16 kHz mono PCM16. Each block spans 20 ms. WebRTC processes 10 ms frames. Silero uses 32 ms windows. The optional local endpoint waits at least the selected pause in low-confidence frames. Gemini automatic detection remains enabled. Speaker playback uses 24 kHz audio with device conversion where needed.

The chat shows connection, microphone startup, response, transfer and recovery states. Input and filtered levels are local RMS summaries. Long stalls discard oldest frames. Use the Stop button, Ctrl+Shift+V or the privacy lock to end a session. Hiding the pet leaves voice running.

## Maintenance

Run `python -m pytest -q -rs tests` in the project environment. The test suite uses simulated streams and cloud clients. Windows-Diagnostics.bat checks available formats. See TEST-NOTES.txt for manual checks. The optional installer workflow is described in RELEASE.md.
