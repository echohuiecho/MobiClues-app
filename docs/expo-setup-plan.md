# MobiClues: Expo client setup plan (Windows)

Goal: replace the Swift iPhone app in `ios/` with a React Native (Expo) app in `mobile/`. The FastAPI server in `server/` stays as it is. The two sides meet only at `contracts/openapi.yaml`, as `AGENTS.md` already requires.

```
MobiClues/
├── contracts/   ← shared HTTP contract (unchanged)
├── server/      ← FastAPI + SQLite (unchanged, run on Windows with mock/cloud providers)
├── ios/         ← Swift app (keep as reference until parity, then archive)
└── mobile/      ← NEW Expo app
```

---

## Phase 0: Windows prerequisites (½ day)

- [ ] Install **Node.js LTS**, **Git**, and **VS Code**.
- [ ] Install **uv** (`powershell -c "irm https://astral.sh/uv/install.ps1 | iex"`).
- [ ] Install **Android Studio**, then create an emulator (Pixel, recent API level).
- [ ] Install **Expo Go** on your iPhone or Android phone.
- [ ] Install **Tailscale** on the PC and the phone. Recommended, because campus Wi-Fi isolates clients.
- [ ] Optional: create an Expo account (`npx expo login`). EAS Build needs one later.

## Phase 1: Run the server on Windows (½ day)

MLX only runs on Apple Silicon, so the committed config won't start on Windows as it is.

- [ ] `cd server && uv sync` (skip `--extra local`, because MLX can't be installed on Windows).
- [ ] `copy .env.example .env`, then set `MOBICLUES_JWT_SECRET`, `MOBICLUES_ADMIN_NAME` and `MOBICLUES_ADMIN_PASSWORD`.
- [ ] In `server/config/default.toml`, set every entry under `[providers]` to `mock`. Use `gemini` or `openai` instead if you add a key to `.env`.
- [ ] There's no `make` on Windows. Run the Makefile commands directly:
  ```powershell
  cd server
  uv run alembic upgrade head
  uv run python -m scripts.seed
  uv run uvicorn app.main:app --reload --host 0.0.0.0 --port 8000
  ```
- [ ] Allow Python through Windows Defender Firewall (private networks).
- [ ] Check that `http://127.0.0.1:8000/healthz` and `/docs` load on the PC.
- [ ] Check that `http://<PC-LAN-IP>:8000/healthz` loads on the phone's browser, or the Tailscale `https://<pc>.ts.net` address after you run `tailscale serve 8000`.
- [ ] Optional: add `scripts/dev.ps1` with the commands above so you have a Windows `make dev`.

## Phase 2: Create the Expo project (½ day)

- [ ] From the repo root: `npx create-expo-app@latest mobile --template default` (TypeScript and Expo Router).
- [ ] Install the core libraries:
  ```powershell
  cd mobile
  npx expo install expo-secure-store expo-camera expo-image-manipulator expo-file-system `
    expo-audio expo-font expo-localization expo-crypto expo-haptics
  npm i @tanstack/react-query openapi-fetch i18next react-i18next zod
  npm i -D openapi-typescript
  ```
- [ ] Copy `ios/MobiClues/Fonts/PixelifySans.ttf` to `mobile/assets/fonts/`.
- [ ] Copy `ios/MobiClues/Audio/*.mp3` to `mobile/assets/audio/`.
- [ ] Copy the PNGs from `Assets.xcassets/*.imageset` to `mobile/assets/images/`.
- [ ] Copy the app icon from `Assets.xcassets/AppIcon.appiconset/AppIcon.png` and set it as `icon` in `app.json`.
- [ ] Create `mobile/.env` with `EXPO_PUBLIC_API_URL=http://10.0.2.2:8000`. That's the Android emulator address. Change it to the LAN or Tailscale address for a real phone.
- [ ] Add `mobile/.env` to `.gitignore` and commit a `mobile/.env.example`.
- [ ] Run `npx expo start` and open the app in the emulator and in Expo Go.

## Phase 3: Generate the API layer from the contract (1 day)

- [ ] Add this script to `mobile/package.json`:
  ```json
  "gen:api": "openapi-typescript ../contracts/openapi.yaml -o src/api/schema.d.ts"
  ```
- [ ] `src/api/client.ts`: an `openapi-fetch` client with base URL `EXPO_PUBLIC_API_URL`. Add middleware for these jobs:
  - Attach `Authorization: Bearer <token>` from SecureStore.
  - Parse `application/problem+json` errors into a `Problem` type (port `Problem.swift` and `UserFacingError.swift`).
  - On a 401, clear the token and send the user back to the login screen.
- [ ] `src/api/retry.ts`: port `RetryPolicy.swift`.
- [ ] `src/api/idempotency.ts`: generate a UUID with `expo-crypto` for each turn or guess, and reuse it when the request is resent.
- [ ] Capture upload: send `multipart/form-data` with an `image` part (the JPEG) and a `meta` part (a JSON string). Don't set `Content-Type` yourself.
- [ ] `src/api/mock.ts`: a mock client that serves `contracts/fixtures/*.json`. This replaces `MockAPIClient.swift`, so you can build the UI without the server running.
- [ ] Wrap the app in a TanStack Query `QueryClientProvider`.

## Phase 4: Port the core layer from `MobiCluesCore` (2–3 days)

| Swift (`ios/Packages/MobiCluesCore`) | Expo (`mobile/src/`) |
|---|---|
| `Networking/TokenStore.swift` (Keychain) | `auth/tokenStore.ts` using `expo-secure-store` |
| `Networking/LiveAPIClient.swift` | `api/client.ts` (Phase 3) |
| `Networking/Outbox.swift` (resend queue and clue journal) | `storage/outbox.ts` using `expo-file-system` (`local-state.json`) |
| `Networking/ServerDiscovery.swift` (Bonjour) | **Dropped.** Type the server URL in Settings. |
| `Privacy/ImageSanitizer.swift` (resize, strip EXIF/GPS) | `privacy/sanitize.ts` using `expo-image-manipulator`. Re-encoding to JPEG drops the metadata. Add a test that checks no EXIF or GPS data remains. |
| `Privacy/TextPIIScanner.swift` | `privacy/pii.ts`: regexes loaded from `contracts/pii_patterns.json` |
| `Privacy/FaceGate.swift` (Apple Vision) | See **Risk 1** |
| `Caching/CardImage.swift` | `expo-image`, which has a built-in disk cache |
| `Models/Domain.swift` | Generated `schema.d.ts`, plus small helper types |

- [ ] Port the tests in `MobiCluesCoreTests` (`ContractTests`, `PrivacyTests`, `NetworkingTests`) to **Jest** with `jest-expo`, using the same fixtures.

## Phase 5: App shell, theme and auth (1–2 days)

- [ ] `src/theme/`: colours from the `Assets.xcassets/*.colorset` files (Retro*, Tier*, Agent*, SurfaceCard), plus the spacing and type from `Design/Retro.swift` and `Components.swift`.
- [ ] Load `PixelifySans` with `expo-font` in the root layout.
- [ ] `src/i18n/`: convert `Localizable.xcstrings` into `en.json`, `zh-Hant.json` and the other languages. A small Node script can do this, since `.xcstrings` is JSON.
- [ ] Expo Router layout:
  ```
  app/
  ├── _layout.tsx          (providers, fonts, auth gate)
  ├── login.tsx            (name and password, server URL field)
  ├── onboarding.tsx       (consent → POST /v1/consent)
  └── (tabs)/
      ├── play/            (home, session, capture, guess)
      ├── inventory/       (tarot cards, item detail, fusion)
      ├── chat.tsx
      ├── trades.tsx
      └── settings.tsx     (server URL, sign out, admin entry)
  ```
- [ ] Auth flow: `POST /v1/auth/login`, save the token, then on launch call `GET /v1/auth/me` to restore the session.

## Phase 6: Port the screens (1–2 weeks)

Port one feature at a time and compare each against the Swift screen.

| # | Swift source | Expo screen | Key libraries |
|---|---|---|---|
| 1 | `Onboarding/OnboardingView` | `onboarding.tsx` | — |
| 2 | `Play/PlayHomeView`, `PlayModel` | `play/index.tsx` | React Query |
| 3 | `Capture/CameraSession`, `CaptureFlowView` | `play/capture.tsx` | `expo-camera`, sanitize, PII, outbox |
| 4 | `Session/SessionViews`, `FirstLook/` | `play/[sessionId].tsx` | — |
| 5 | `Inventory/InventoryView`, `TarotCard` | `inventory/` | `react-native-reanimated` for the card flip |
| 6 | `Fusion/FusionRevealView` | `inventory/fusion.tsx` | reanimated |
| 7 | `Chat/ChatView`, `ChatModel` | `chat.tsx` | — |
| 8 | `Trades/TradesView`, `TradesModel` | `trades.tsx` | — |
| 9 | `Settings/SettingsView` | `settings.tsx` | — |
| 10 | `Admin/AdminArtifactsView` | `settings/admin.tsx` | Shown only when `role === "admin"` |

- [ ] Audio: port `AppAudio.swift` and `SoundCue.swift` (bgm, tap, tarot, win, wrong_answer) using `expo-audio`.
- [ ] Motion and haptics: port `Design/Motion.swift` using reanimated and `expo-haptics`.

## Phase 7: Builds and devices (1 day, then ongoing)

- [ ] Android: `npx expo run:android` locally, or EAS Build for an APK.
- [ ] iPhone: you can't build iOS on Windows.
  - Use **Expo Go** while you only use Expo SDK modules.
  - Once you add a native module (for example face detection), use **EAS Build** (`eas build -p ios --profile development`). It needs an Apple Developer account.
- [ ] For HTTPS, use the Tailscale address. Allow cleartext HTTP in `app.json` only in the development profile.

## Phase 8: Parity check and handover (1–2 days)

- [ ] Walk through `docs/demo-script.md` from start to finish on the Expo app.
- [ ] Check that every `contracts/fixtures/problem_*.json` error shows the right message in the UI.
- [ ] Privacy checks:
  - EXIF and GPS are stripped.
  - Faces are blocked.
  - PII in text is blocked before upload.
  - Nothing sensitive is logged.
- [ ] Update `README.md`, `AGENTS.md` and `docs/setup.md` for the `mobile/` app.
- [ ] Add an ADR: `docs/adr/012-expo-client.md`.
- [ ] Move `ios/` to `legacy/ios/`, or delete it once the Expo app matches.

---

## Risks and decisions

1. **On-device face detection.** `FaceGate.swift` uses Apple Vision, and Expo Go has no equivalent. There are two options:
   - **A:** Use `react-native-vision-camera` with an ML Kit face-detector plugin. This keeps the check on the phone, but it needs a development build through EAS.
   - **B:** Rely on the server check in `server/app/safety/faces.py` (it returns `problem_face_detected`). This works in Expo Go, but the photo leaves the phone before it's checked.
   - Recommendation: use **B** while you develop and switch to **A** before any study with real participants. Your consent wording depends on checking on the phone first.
2. **No local models on Windows.** Develop with `mock` and demo with `gemini` or `openai`. Keep the daily spending cap in `[budget]`.
3. **Contract drift.** Never edit `schema.d.ts` by hand. Run `npm run gen:api` after every server contract change, and only add to the contract, never change it in a breaking way.
4. **Server URL on campus.** Hard-coded LAN IPs break often. Make the Settings URL field the default and keep Tailscale as the main way to connect.

