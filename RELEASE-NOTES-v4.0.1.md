# Desktop AI Pet v4.0.1

Download **DesktopPetAI-v4.0.1-Setup-x64.exe** from Assets for Windows 10 or 11 x64. Quit the old pet from the tray before installing. Setup includes Python and the local voice processors. Gemini Live requires internet access and your own API key.

## Microphone and conversation fixes

- The pet shows **Listening** after the first microphone packet arrives. Chat now shows input levels, filtered levels and dropped packets. A silent input and a disconnected microphone have separate indicators.
- The local speech detector respects your selected pause and protects quiet words at the end of a sentence. If you pause often, try 650–800 ms in General & Voice.
- One-turn mode stops forwarding audio after the first complete reply, even during playback interruptions. Full duplex has its own switch in Mic & Audio. Previously saved preferences are preserved where available.
- Screen highlights now keep an inactive mic off by default. You can opt into follow-up voice in Shortcuts. Active sessions buffer brief microphone input during image transfers.
- Clearing a conversation stops Live and discards pending transcripts. The app also rechecks visible windows after capturing a shared frame.

## Controls and verification

Use **Ctrl+Shift+V** to toggle voice and **Ctrl+Shift+P** to lock the mic and screen. Full duplex is on for new profiles and can send room audio to Gemini while the pet is speaking.

The installer is unsigned. Compare its SHA-256 with the accompanying checksum before installing. The source ZIP is intended for developers.
