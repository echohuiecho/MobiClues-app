# ADR-009: Stubbed iOS audio slots

The phone plays short cues (button tap, tarot open, win) and a looping ambient bed through `AppAudio`. Resource names are fixed in `SoundCue` / `MusicTrack`. Missing files are a quiet no-op, so the UI can ship before assets exist. Files live under `ios/MobiClues/Audio/` and are documented in `docs/ios-audio.md`. The ambient session category keeps the silent switch and mixes with other audio. Settings can mute effects and music separately.
