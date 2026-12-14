# TradeGuard Mobile

TradeGuard is a React Native + Expo trading control center with a FastAPI cloud backend.

## Current architecture
- **Mobile:** React Native, Expo Router, TypeScript
- **API:** FastAPI, Python 3.12
- **Database:** PostgreSQL
- **Broker integration:** cTrader Open API OAuth + cloud connection
- **Market stream:** authenticated WebSocket backed by cTrader spot subscriptions
- **Risk gates:** server-side validation, risk checks, broker-verified FX sizing, and capped Live execution
- **CI:** GitHub Actions runs mobile TypeScript checks and backend compilation

## Build an Android APK locally on Windows

The Android APK can be built on your own Windows PC; an EAS build is not required.

1. Install Node.js LTS, a compatible JDK (JDK 17 for the current Expo/Gradle setup), and Android SDK platform/build tools.
2. Open PowerShell in the cloned repository. The script defaults to `C:\Android\Sdk`; pass `-SdkPath` if your SDK is elsewhere.
3. Run:

   ```powershell
   Set-ExecutionPolicy -Scope Process Bypass
   .\scripts\build-android-local.ps1
   ```

4. To install the newly built debug APK on a USB-debugging-enabled Android device:

   ```powershell
   .\scripts\build-android-local.ps1 -Install
   ```

5. To clean Gradle outputs before rebuilding:

   ```powershell
   .\scripts\build-android-local.ps1 -Clean
   ```

The APK output is `android\app\build\outputs\apk\debug\app-debug.apk`. The script runs `npm ci`, validates Expo configuration, generates the native Android project with Expo prebuild only if the Gradle wrapper is absent, and builds with local Gradle. It never submits an EAS cloud build. Keep Firebase configuration private; if you need push notifications, provide your own `google-services.json` or set `GOOGLE_SERVICES_JSON`.

## Install options

### 1) Installable web app (PWA) — fastest
The web build is a fully installable Progressive Web App: manifest, service worker, icons and offline shell are included.

- **Android/Chrome:** open the app in Chrome and use the "Install TradeGuard" banner (or the install icon in the address bar).
- **iPhone/iPad (Safari):** open the app, tap Share → "Add to Home Screen". It launches full-screen like a native app.

Once installed it works offline (app shell) and keeps showing the last good API data if the network drops. No store account is required.

### 2) Android debug APK via GitHub Actions
A CI workflow (`.github/workflows/android-apk.yml`) builds a real Android APK on every push/PR to `main` and on demand:

1. In the GitHub UI open **Actions → Android APK → Run workflow** (or wait for a push to `main`).
2. When the run is green, open its **Artifacts** tab and download `tradeguard-android-debug-apk`.
3. On `main` the APK is also attached to a GitHub **Release** automatically.

Install the APK on a device with "Install unknown apps" enabled. This is a debug-signed build for testing — not for Play Store distribution.

The APK always points at the production API endpoint (`EXPO_PUBLIC_API_URL` default); to target another backend, export the variable before the prebuild step.

## cTrader configuration
Configure these variables in the backend deployment environment; do not commit broker secrets:
- `CTRADER_CLIENT_ID`
- `CTRADER_CLIENT_SECRET`
- `CTRADER_REDIRECT_URI` (must match the redirect URI registered with cTrader)
- `DATABASE_URL`
- `JWT_SECRET`

Token encryption currently derives its key from `JWT_SECRET`. Keep this value stable across deployments so previously stored OAuth tokens remain decryptable.

## Verification and safety
- GitHub Actions checks compilation and TypeScript; a green workflow is not a substitute for connecting a real authorized cTrader account.
- Current code supports Demo and capped Live FX execution; Live is not view-only. Broker-verified sizing, account binding, attached protection, and risk gates remain mandatory.
- cTrader order processing builds broker-verified FX sizing evidence; the worker rejects entries when exact symbol/account sizing is unavailable. Do not remove this guard by guessing a lot size.
- A running backend health endpoint confirms process availability only; it does not prove OAuth, streamed ticks, account balance refresh, or order placement work.

## Known gaps
- Validate demo orders with a broker-authorized account. Symbol-specific,
  broker-verified sizing and fail-closed guards are implemented in `main`;
  the authorized-account demonstration run is what remains. (The old draft
  completion branch, PR #4, was reconciled on 2026-12-11 and closed — `main`
  superseded all of its changes.)
- Confirm the deployed FastAPI Cloud service is using the latest `main` revision. The Render service registered for this repository is suspended and should not be treated as the active API deployment.
- Device-level testing is still required for app background/resume behavior, account display, and quote freshness.

## Status update — 2026-12-10

- **13 upgrade PRs merged (#43–#55)**, all CI-green: Expo SDK 58 (+ RN
  0.88 / react-native-svg14), GitHub Actions majors, cTrader OAuth refresh
  tokens with reuse detection,1-hour access-token TTL + session list,
  Android16KB page-size + NDK 28.2, FastAPI CORS, release runbook, Play
  Store listing pack, in-app account deletion, and web hosting for the
  privacy policy.
- **PR #4 reconciled and closed** — every feature it promised exists on
  `main` in equal or stronger form (analysis in the PR comments); merging
  it would have reverted two months of audit work.
- **Security/audit posture:** backend suite **565 tests** green; npm
  audit = 6 moderate (css-what ×3 runtime via react-native-svg, minimatch
  ×2 build-time) deliberately unfixed — fixes require breaking majors,
  rationale recorded in PR #50. No high/critical advisories.
- **Release artifacts:** `app.json` version **0.5.8** / versionCode **23**;
  store listing copy, Data Safety mapping, content-rating guidance,
  feature graphic and512×512 icon all live in `docs/PLAY-LISTING.md` +
  `assets/play/`.
- **Web presence (informational only — the product is the mobile app):**
  https://tradeguard-mobile.vercel.app/ serves the landing page and the
  Play-required privacy policy (`/privacy.html`); no app UI is served.
- **Still open (all user-side):** signing-key decision
  (`docs/RELEASE-RUNBOOK.md` §1), backend deploy to FastAPI Cloud (§2 —
  also enables web/API CORS), device smoke test (§3), broker-authorized
  Demo validation, then the Play closed test (12 testers × 14 days).


## Status update — 2026-10-12

- Latest `main` CI passed mobile TypeScript and backend compile checks at commit `51df0423fac296d9033dbe435de898b5189617fa` and the subsequent documentation update.
- PR #4 remains a draft and must not be merged without reconciliation; it has diverged substantially from `main`.
- Account currency lookup was not verified against the installed cTrader SDK and was backed out. The account response still reports `currency: null`; today P/L and drawdown also remain unavailable rather than using fabricated values.
- The cTrader command worker intentionally refuses automated orders when broker-calculated `broker_volume` is absent. Implement symbol-specific risk sizing and prove it with authorized Demo orders before describing auto-trading as complete.
- The Render service registered for this repository is suspended, with the last live deployment pointing to an October 4 commit. The intended FastAPI Cloud revision could not be confirmed from this connection.
- Live account viewing is supported in code, but execution is restricted to Demo. OAuth, fresh broker ticks, account refresh and SL/TP behavior still require a broker-authorized test; physical Android background/resume and quote freshness are also unverified.
- PR #5 was closed unmerged because its account-currency enhancement could not be verified.

Do not mark TradeGuard as complete until deployment revision, cTrader account/market-data integration, symbol-specific sizing, and Android verification have all passed.


## Analysis and bot-readiness explanations — 2026-12-10

The Strategy Lab now separates two questions: whether the **market evidence**
supports a setup, and whether the **bot controls and trading session** would admit
a new cTrader entry. Bot readiness reports ADMITTED, BLOCKED, or POLICY_REVIEW;
it does not claim that the setup will profit or that execution has been tested.

- Explanations use existing technical indicators, validation, and control state.
  They are rules-based, not a new Olympbroker AI engine or proprietary algorithm.
- Readiness checks account selection, bot/emergency state, and the user's session
  policy. The independent cTrader worker still performs the authoritative final
  checks, including broker sizing, attached protection, Live risk caps, account
  binding, and policy reload immediately before submission.
- Missing policy/account state is never presented as admitted. Analysis can run
  while entry readiness is blocked. This endpoint is advisory; it does not start
  the bot or submit an order.

## High-risk profile acknowledgement — 2026-12-10

- The adaptive profit profile (up to x100 on Demo) now requires a **one-time
  acknowledgement** before any entry whose multiplier exceeds 1.0 is queued.
  The multiplier values themselves are unchanged, and Live keeps its hard cap.
- `GET/PUT /v1/bot/risk-acknowledgement` stores the affirmative confirmation in
  the audit log; only `acknowledged: true` is accepted (HTTP 400 otherwise).
- Enforcement sits in the single auto-execution queue chokepoint in
  `auto_trade_cycle`, immediately before `queue_bridge_command`. Missing or
  unreadable acknowledgement state fails closed (entry skipped + blocked
  notification); storage errors propagate instead of authorising.
- Autopilot shows an amber **ACKNOWLEDGEMENT REQUIRED** panel with an explicit
  "I understand" button, or an ACKNOWLEDGED line once confirmed.

Session lifetime — 2026-12-10

- Newly minted **access** tokens expire after **1 hour** by default (was 7
  days, originally 30). Tune with `SESSION_TTL_SECONDS`; values are clamped
  to 10 minutes–30 days.
- Sessions stay alive through **rotating refresh tokens** (30-day sliding
  window): the app silently exchanges an expired access token via
  `POST /v1/auth/refresh`, which mints a new pair for the same session.
  Replaying an already-rotated refresh token revokes the session (leak
  response), and every rotation is audited.
- Tokens already issued keep the expiry baked into their `exp` claim until they
  lapse or are revoked by logout-all / password change.
- `backend/schema.sql` is now clearly marked **obsolete** — runtime
  `app.db.ensure_schema()` is the authoritative schema; do not apply the old
  singleton `bot_state` snapshot to a current database.

Per-device sessions — 2026-12-10

- New sign-ins mint a `jti` and a row in `user_sessions` (user-agent, created,
  last-seen). `current_user` verifies the session row exists and is not revoked;
  `last_seen_at` is refreshed at most once per 5 minutes.
- `GET /v1/auth/sessions` lists active sessions with a "current" marker;
  `DELETE /v1/auth/sessions/{id}` revokes one device (always user-scoped).
- Settings gained an **Active Sessions** panel with per-device revoke.
- Password change and logout-all revoke all session rows; login/register mint a
  fresh one. Tokens issued before this upgrade have no `jti` and remain valid
  until expiry or a version bump (they simply don't appear in the list).

Password change — 2026-12-10

- `POST /v1/auth/password` verifies the current password (throttled like login:
  5 failures per email+IP per 5 minutes), requires a new password of 8+ characters
  that differs from the current one, then updates the hash, bumps
  `token_version` (revoking every other session), audits the event, and returns
  a fresh token so this device stays signed in.
- Settings gained a **Change Password** panel with masked inputs.
- Corrected stale Settings copy: Live account selection now describes the actual
  capped Live FX behaviour (2% per trade, 6% daily stop, 12% drawdown) instead of
  claiming Live execution is disabled, and the safety panel no longer says
  "DEMO-ONLY".

Login throttling — 2026-12-10

- Failed sign-in attempts are limited to **5 per email+IP per 5 minutes**
  (sliding window, thread-safe, in-process); further attempts receive HTTP 429
  with `Retry-After`, even with the correct password until the window expires.
- A successful login clears the failure history for that key.
- Failures are also persisted to the `auth_throttle` Postgres table (created by
  the runtime schema), so **multiple backend instances share one budget**; the
  in-memory limiter remains a per-process fast path. Expired rows are pruned on
  write, and database errors fail open (the credential query itself cannot
  succeed while the database is down).

Session revocation — 2026-12-10

- Session tokens now carry a per-user `token_version`; `POST /v1/auth/logout-all`
  bumps it (with an audit event), immediately invalidating every previously
  issued token. The Settings **Sign out** action calls it best-effort before
  clearing the local token, so offline sign-out still works.
- Legacy tokens without a version claim are treated as version 0 and keep
  working until the first logout-all; logins mint tokens at the current version.
- The column is added by the runtime `ensure_schema` migration
  (`users.token_version`), so no manual migration is required.
- Limitation: already-open WebSocket market streams are not cut mid-session;
  they end on disconnect, and new connections fail immediately after revocation.

Dependency hardening — 2026-12-10

- Scoped npm `overrides` for `decode-uri-component` (0.5.1) and `postcss`
  (8.5.34) clear the critical and several high advisories without
  `npm audit fix --force`. A `tar` override was tried and reverted: it broke
  `expo prebuild` (caught by CI), so tar stays at 7.5.24 with `@expo/cli`.
- Two build-time highs remain (`image-size` 1.2.1 and `tar` 7.5.24): both are
  fixed only by versions incompatible with the Expo 54 toolchain. Resolve them
  via a supported Expo upgrade, not forced overrides. Re-run
  `npx expo prebuild -p android` after dependency changes — web export alone
  does not exercise template extraction.

Market-stream credentials — 2026-12-10

- WebSocket market streams now authenticate with short-lived, single-purpose
  tickets (2 minutes) fetched from `GET /v1/auth/stream-ticket`, so the
  long-lived API token no longer appears in WebSocket URLs or proxy/access logs.
- Stream tickets are rejected by every API endpoint (`purpose` claim is blocked
  in `_decode_token`), and are re-minted after each socket close or expiry.
- The backend still accepts the legacy `token` query parameter for older app
  builds during the release transition; remove it once updated clients are
  widespread.

Indicator correctness — 2026-12-10

- ADX14 now uses Wilder smoothing for +DI/-DI and the DX series rather than a
  single raw window reading; because thresholds were tuned on the old values,
  Demo scans should be re-observed after deployment.
- EMA200 is reported as null with an availability flag below 200 candles instead
  of substituting the mean of the available window; trend classification falls
  back to EMA20/50 until full history is present.
- Flat-market RSI returns neutral 50 instead of 100.

Trading-session upgrade — 2026-12-10

The **Autopilot → Trading session · UTC** panel now configures new automated
cTrader entries independently of signal scanning. Save distinct start/end UTC
hours, starting weekdays (Monday=0), and allowed Demo/Live environments.
The end hour is exclusive. Overnight windows belong to their starting weekday;
for example Friday 22:00–02:00 includes Saturday until 01:59:59 UTC.

- Disabled by default to preserve existing behavior; disabled means unrestricted
  hours, **not** disabled trading. Enabling a window blocks environments not selected.
- `GET/PUT /v1/bot/trading-session` requires authentication and persists user-scoped
  settings in the existing `audit_events` table. No new schema migration is needed.
- The cTrader entry worker reloads policy immediately before broker submission,
  including for already-queued entries. Storage/validation failures block entry.
- Windows never close existing positions, start the bot, change mode, enable AI
  approval, or bypass sizing/protection/risk checks. Manual closes remain available.
- Signals and analysis continue outside the window. Legacy MT5 entry paths are not
  covered by this cTrader feature and should not be enabled alongside it.
- Deploy the backend before the mobile/web update. The panel reports unavailable
  settings against older backends rather than pretending a policy was saved.

See [the audit and upgrade log](docs/AUDIT-2026-12-10.md) for all eleven
upgrades, findings, and the release checklist, and
[the release runbook](docs/RELEASE-RUNBOOK.md) for the remaining
pre-release steps (signing-key decision, backend-first deployment, device
smoke test, version bump). Outstanding blockers: the Android signing-key
decision and deployment with broker-connected Demo observation — the
build-time dependency advisories were cleared by the Expo SDK 58 upgrade.
Older status notes above are historical, not verification of the current
deployed revision.
