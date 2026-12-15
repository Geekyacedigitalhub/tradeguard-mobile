# TradeGuard Release Runbook

Everything left to do before the app is public, in order, in plain language.
The engineering work (audit upgrades #43, CI #44, Expo SDK 58 #45, refresh
tokens #46, 16KB alignment #47, 1-hour access TTL #48) is merged and green —
this runbook covers the decisions and steps that are **yours**.

## Order of operations (do them in this order)

1. **Decide the signing key** (§1) — must be settled *before* anyone installs
   a public build.
2. **Deploy the backend** (§2) — always before releasing the app.
3. **Smoke-test on a real device** (§3).
4. **Bump the version and cut the release build** (§4).
5. **Publish**, then treat the signing key as frozen (§5).

---

## 1. The signing key — plain English

**What it is.** Every Android app is signed with a private key — think of it
as the app's fingerprint. Android compares fingerprints on every update.

**The rule.** An installed app will **only update in place** if the new APK
was signed with the *same* key. Different key → the install is rejected and
the user must uninstall (losing all local data) before installing again.

**Current state (the thing to decide on).**

- The keystore lives in the repo at `signing/tradeguard-release.keystore`
  (PKCS12), and its password is in the CI workflow
  (`signing/tradeguard-release.keystore`, password `tradeguard-demo-2026`).
- Anyone with access to the repository can therefore sign releases of your
  app. For a private repo with trusted collaborators this is *convenient*;
  for anything public-facing it is a real weakness.
- CI has a fallback: if the keystore file is ever missing, it generates a
  **brand-new random key** and warns. Builds from that run would not update
  any previously installed build — so the file must stay present.

**Why now is the cheapest moment to change this.** *Nobody has the app
installed yet.* Rotating the key today costs nothing. Rotating it after
users have installs breaks every one of them (they'd all have to
uninstall/reinstall).

**Your options:**

- **Option A — keep it as-is.** Acceptable for a private beta with people
  you trust. Document that the repo must never become public.
- **Option B — rotate and move it out of the repo (recommended before any
  public release):**
  1. Generate a new keystore on your own machine:
     `keytool -genkeypair -v -keystore tradeguard-release.keystore -alias tradeguard -keyalg RSA -keysize2048 -validity10950 -storetype pkcs12`
     (choose a strong password — do **not** reuse `tradeguard-demo-2026`).
  2. Store it somewhere safe *outside* git (password manager + encrypted
     backup). You will also need the `.p12`/keystore for Play App Signing
     later if you publish to Play.
  3. Add it to GitHub as repository secrets:
     `gh secret set TG_KEYSTORE_B64 --body "$(base64 -w0 tradeguard-release.keystore)"`
     and `gh secret set TG_KEYSTORE_PASS` with the password.
  4. Update `.github/workflows/android-apk.yml` to write the keystore from
     the secret instead of copying from `signing/`, then delete
     `signing/tradeguard-release.keystore` from the repo.
  5. Note: deleting it does not erase git history. If the repo is (or ever
     was) public, treat the *old* key as permanently compromised — that is
     another reason the rotation is free **now** and expensive later.

**Never** let CI generate a new key per build (the fallback), and **never**
rotate the key casually after release — it bricks in-place updates.

> Standing instruction: the keystore has not been rotated or removed because
> that needs your explicit release decision. Choose A or B above.

---

## 2. Deploy the backend FIRST

The live API is `https://tradeguard-api.fastapicloud.dev` (FastAPI +
PostgreSQL; `backend/Dockerfile` runs `uvicorn app.main:app` on port 8000;
`runtime.txt` pins Python 3.12).

**Steps:**

1. Deploy the current `main` backend code the same way it was deployed
   originally (platform git-redeploy or `docker build backend/`).
2. Environment variables:
   - `DATABASE_URL` — PostgreSQL connection string (unchanged).
   - `JWT_SECRET` — keep it the same as today. (Changing it logs everyone
     out immediately — sessions and stream tickets become invalid.)
   - `SESSION_TTL_SECONDS` — optional; defaults to **3600** (1 hour),
     clamped 10 min–30 days. Refresh tokens slide sessions for 30 days.
3. **No manual database migration.** `app.db.ensure_schema()` runs at
   startup and creates/alters everything (refresh-token columns on
   `user_sessions`, `trading_sessions`, `risk_ack` storage, …).
4. Verify: `curl https://tradeguard-api.fastapicloud.dev/health`.

**Why backend before app:** the new backend keeps working with old APKs
(they simply never call the refresh endpoint), while a new APK pointed at an
old backend would never receive refresh tokens. If you have an older test
APK on a phone, update it after the backend deploy — otherwise you will be
re-logging in every hour (the old build has no silent-refresh code).

---

## 3. Device smoke-test checklist

On a real Android device (ideally also one Android 15+ phone):

- [ ] Fresh install → **register** a new account → dashboard loads.
- [ ] Kill the app completely → reopen → still signed in.
- [ ] Market stream shows **LIVE** (ticks flowing); toggle airplane mode →
      stream recovers.
- [ ] Autopilot: start demo → stop → emergency stop all respond.
- [ ] Risk acknowledgement panel appears for amplified (>1.0) entries and
      the **I UNDERSTAND** button persists.
- [ ] Settings → change password → other sessions signed out, this device
      stays in.
- [ ] Settings → sessions list shows this device; **logout all** works.
- [ ] (Refresh-flow spot check, optional) Point a test build at a backend
      with `SESSION_TTL_SECONDS=60`, wait two minutes, tap around — you
      should stay signed in without any prompt.
- [ ] App survives backgrounding for a while and returns without a crash
      (the New-Architecture crash that forced `newArchEnabled=false` must
      not reappear).

---

## 4. Cut the release build

1. Bump in `app.json`: `"version"` (currently `0.5.8`) and
   `"android": { "versionCode": ... }` (currently `23` — every release must
   increment it or Android treats it as the same release).
2. Push to `main` — CI (`Android APK` workflow) builds the **signed release
   APK** *and* the **Play App Bundle (`.aab`)** in one gradle run, verifies
   both, runs the 16KB alignment check (64-bit must be clean), and uploads
   the `tradeguard-android-release-apk` + `tradeguard-android-release-aab`
   artifacts plus a best-effort GitHub release (APK + AAB attached).
3. Device install (smoke test): `adb install -r app-release.apk`.
4. **Play Console upload:** download the `.aab` from the
   `tradeguard-android-release-aab` artifact and upload it to the closed
   testing track. Play re-signs it via Play App Signing (§5) — the APK is
   only for sideload/smoke testing.

---

## 5. After publishing

- The signing key is now **frozen** — see §1 for why it must never change
  casually.
- If you later publish to Google Play, enroll in **Play App Signing**
  (Play then holds the key; you upload with an upload key).
- CI checks that matter on every future PR: backend tests (565), TypeScript,
  APK + AAB build, TG16K (64-bit 16KB alignment), `npm audit` posture.
