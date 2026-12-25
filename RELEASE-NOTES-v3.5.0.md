# DesktopPetAI v3.5.0 Release Notes

## Highlights

### 1. Live Screen Vision (`Screen Vision: ON`)
- Connected the Chat Popup **Screen Vision: ON** toggle directly to `GeminiLiveManager` and `FallbackVoiceManager` (stays active until toggled OFF or Privacy Lock is enabled).
- Added a lightweight `_live_screen_loop()` (~1.5s change detection + 6s refresh) via `capture_live_frame()` so Gemini immediately sees new pages/tabs instead of answering from stale screenshots.
- Automatically skips private browsing and blocked app windows (`src/privacy.py` rules).
- Instant screen attachment in text chat when `review_before_sharing` is OFF (no 3-second review popup on every message).

### 2. Reliable First-Time Underline Explanation
- Switched `_send_media_loop()` in `src/gemini_live.py` to send `full_jpeg`, `crop_jpeg`, and the underline prompt atomically via `session.send_client_content(..., turn_complete=True)` (with cold-start paced `send_realtime_input` fallback).
- Eliminates the cold-session race where the first underline replied that it could not see the screen.

### 3. Fast, Echo-Safe Voice Interruption (Barge-In)
- Added `Cleaner.raw_level` (post-echo-removal, pre-AGC RMS) in `src/audio_quality.py` so barge-in no longer triggers false positives from AGC-boosted echo or misses normal speech.
- Added instant speaker stream `abort()` and `_suppress_playback_until_turn_end` in `src/gemini_live.py` to stop stale in-flight server audio chunks from double-speaking after an interruption.
- Tuned barge-in to 2 consecutive frames (~128ms) with separate headphone (`190`) and speaker (`420`) RMS thresholds and shorter echo tail (`0.25s` speaker / `0.08s` headphones).

### 4. Strict Language Mirroring (Auto Mode)
- Removed Hinglish bias from `prompt_instruction(..., auto_mirror=True)` and omitted `preferred_language` from the injected profile in Auto mode so speaking or typing in English reliably produces 100% English replies (and Hindi -> Hindi, Hinglish -> Hinglish).
- Excluded common short English words from Hinglish detection vocabulary.

### 5. Quick Controls & Reliability Fixes
- Fixed Windows system volume control (`control_volume`) by adding `comtypes.CoInitialize()` on worker threads, newer `pycaw` `EndpointVolume` support, and a zero-dependency Windows Core Audio (`IAudioEndpointVolume`) PowerShell fallback.
- Upgraded WMI brightness fallback from deprecated `Get-WmiObject` to `Get-CimInstance | Invoke-CimMethod`.
- Updated `DEFAULT_LIVE_MODELS` and `DEFAULT_TEXT_MODELS` in `src/config.py` to valid Gemini fallback model names.
- Updated `ProactiveSpeaker` to prefer `send_client_content` with `send_realtime_input` fallback.
