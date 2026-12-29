# Desktop AI Pet v4.2.0

Download **DesktopPetAI-v4.2.0-Setup-x64.exe** for Windows 10 or 11 x64. Quit the previous pet from the tray before installing. The installer bundles Python and the local audio and OCR models. Existing profiles, microphone choices and privacy settings carry over.

## Lower startup memory

The pet starts in Balanced mode. Voice processing loads on demand, even after you open Settings. The first conversation can take a few extra seconds to prepare. Turn on **Settings → Pet → Keep voice ready** if you prefer to prepare voice at startup. Libraries loaded during a conversation may stay in memory until you quit.

## Two new modes in Settings → Pet

- **Gaming** hides the pet when another app goes fullscreen, reduces animation work and checks the active window less frequently.
- **Battery Saver** slows animations and desktop checks. You can select it manually whether plugged in or running on battery.

Both modes use on-demand voice. Switching back to Balanced restores the previous standby choice. Your selected audio profile, voice EQ, reply speed and speech detection remain independent of these modes. Hiding the pet leaves active voice sessions running. Press **Ctrl+Shift+P** to lock the mic and screen.

## Rendering, OCR and packaging

- Hidden pets release their movie cache. Small looping animations reuse frames. Locked or disabled underline gestures stop polling.
- Sensitive-text detection runs in a local worker that exits after 25 seconds of inactivity. The next scan reloads the model. Always check the preview yourself.
- The offline benchmark separates UI, idle, hidden and voice-ready memory and verifies the correct animation after sleep.
- The Windows setup package uses stronger compression. Gemini features require your own API key and internet access.

The installer is unsigned. Check its SHA-256 against the accompanying checksum before use. [Hinglish setup guide](https://github.com/roushanbob/desktop-ai-pet/blob/v4.2.0/START-HERE.md) · [Performance measurements](https://github.com/roushanbob/desktop-ai-pet/blob/v4.2.0/BENCHMARK.md)
