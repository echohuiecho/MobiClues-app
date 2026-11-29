# iOS audio slots

Sound is wired in the app. Until files are present, every cue is silent.

Put files in `ios/MobiClues/Audio/`. The synchronized Xcode group picks them up; rebuild the app after adding them. Accepted extensions: `caf`, `m4a`, `wav`, `mp3`, `aiff`.

| Slot | Filenames tried (first match wins) | When it plays |
| --- | --- | --- |
| Button tap | `tap`, `sfx_tap`, `ui_tap` | Primary retro buttons on press |
| Tarot card | `tarot`, `sfx_tarot`, `card_open` | Inventory tarot overlay appears |
| Win | `win`, `sfx_win`, `victory` | Congratulations cover opens |
| Wrong answer | `wrong_answer`, `wrong`, `miss` | A guess that does not name the artifact |
| Background | `bgm`, `ambient`, `music`, `background` | Loops while the main tabs are open and the scene is active |

Settings has toggles for effects and music. Playback uses the ambient audio session, so the silent switch mutes the app and other audio can mix in.

Short UI hits work well as mono CAF or M4A under about half a second. Keep the bed quieter than the effects; the player already starts the bed at 35% volume.
