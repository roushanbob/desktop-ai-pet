# Desktop AI Pet v4.1.0

Download **DesktopPetAI-v4.1.0-Setup-x64.exe** from Assets for Windows 10 or 11 x64. Quit the previous pet from the system tray before installing. Setup includes Python and the local audio tools. Gemini chat and voice require an internet connection, your own API key and available quota.

## Voice and microphone

- Adjust voice EQ and reply speed in **Mic & Audio**. Choose the end-of-speech pause in **General & Voice**. The speech detector now counts short audio blocks more accurately and preserves quiet word endings.
- Speaker mode checks for your voice before interrupting playback. Choose **Headphones** to enable full duplex. The mic meter helps distinguish a silent input from a disconnected microphone.
- Improved recovery after empty streams, rapid restarts and device interruptions. One-turn mode stops the mic after a reply.

## Desktop and screen sharing

- The pet can hide during fullscreen apps, change its mood with your activity and remember its position after dragging.
- Preview a highlighted area before sharing it. With preview enabled, only the approved image is sent. Highlighting keeps an inactive microphone off by default.
- Live Screen Vision asks before sharing full-display images during voice sessions. Use **Ctrl+Shift+P** to lock the microphone and screen. Hiding the pet leaves voice running.
- Clearing a conversation discards pending text and voice transcripts.

## Settings and upgrades

- Saved API keys move to Windows account protection on first load. Older builds cannot read the protected key. Keep your key available if you switch back.
- New profiles start with Quick Controls off. Existing preferences carry over.
- **Settings → Gemini → Test API** checks your account with sample requests, which may use quota.

## Verify your download

The installer is unsigned. Compare its SHA-256 with the accompanying `.sha256` file before installing. Source users can follow the [Hinglish setup guide](https://github.com/roushanbob/desktop-ai-pet/blob/v4.1.0/START-HERE.md).
