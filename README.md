# Desktop AI Pet v4.1.0

An animated Windows desktop companion with Gemini Live voice, multilingual chat, screen explanations, local memory and reminders.

**[Download the Windows x64 installer](https://github.com/roushanbob/desktop-ai-pet/releases/download/v4.1.0/DesktopPetAI-v4.1.0-Setup-x64.exe)** · [Release notes and checksum](https://github.com/roushanbob/desktop-ai-pet/releases/tag/v4.1.0) · [Hinglish guide](START-HERE.md)

Quit the old pet from the system tray before installing. The Windows 10/11 x64 installer includes Python and the local voice processors. The installer is unsigned. Verify its SHA-256 against the release checksum. Gemini needs your own API key and internet access.

To run from source, extract into a fresh folder, install Python 3.11 x64 and run `Setup-and-Check.bat`, then `Start-Pet.bat`. Both versions use the same Windows profile. Saved keys migrate to Windows account protection, so earlier versions may require re-entry.

## What is included

- Gemini Live and text chat, Hindi, Hinglish and English, six animated pets and local reminders.
- Fullscreen auto-hide and foreground activity moods. Position is saved after dragging.
- Speaker echo protection, headphone duplex, soft speech handling, a local mic meter, pitch-preserving speed control and voice EQ.
- Optional local memory, quick controls, previewed highlights, Live Screen Vision and privacy lock.

## Data flow

Live audio and chat use Gemini. Live Screen Vision can periodically share the full display under the pointer after consent. Highlight and chat previews are separate settings. A disabled highlight preview permits immediate full-display and close-up uploads. OCR can miss sensitive information. Inspect previews before confirming. Hiding the pet does not stop voice. Reminders may use Edge TTS. Local context can be included in Gemini prompts when enabled.

On Windows, the app saves the API key using the current user's DPAPI in settings.json and settings.bak. This does not encrypt the local memory database. A blank key field also supports GEMINI_API_KEY or GOOGLE_API_KEY in the process environment.

## Verification

Run `python -m pytest -q -rs tests` inside the project environment. See [test notes](TEST-NOTES.txt), [validation scope](VALIDATION.txt) and [release build guide](RELEASE.md). No profile, API key, build environment or installer is bundled.
