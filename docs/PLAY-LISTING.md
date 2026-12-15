# Google Play store listing — TradeGuard (draft)

Ready-to-paste drafts for every Play Console field, plus the compliance
checklist. Cross-references [RELEASE-RUNBOOK.md](RELEASE-RUNBOOK.md).

## Store listing basics

| Field | Value | Limit |
|---|---|---|
| App name | `TradeGuard: Demo Trading Bot` | 30 chars |
| Short description | `Practice FX trading with an automated bot, live analysis and hard risk gates.` | 80 chars |
| Full description | see below | 4,000 chars |
| App icon | **ready**: `assets/play/icon-512.png` (512×512, exported from the1024 source) | exactly 512×512 |
| Feature graphic | `assets/play/feature-graphic.png` (generated, ~1024×500) — replace with a designed version any time | 1024×500 |
| Category | **Finance** | — |
| Tags | trading, portfolio, education, utilities | — |
| Contact email | your support address (required; also shown to testers) | — |
| Privacy policy URL | `https://tradeguard-mobile.vercel.app/privacy.html` — **live**, served from `public/privacy.html` (Vercel project `tradeguard`) | — |

### Full description (draft, ~3,100 chars)

```
TradeGuard is a trading technology tool for practising automated FX, metal,
index and crypto trading — with hard risk protection built in. It connects to
your cTrader account in Demo mode, analyses the market, and can run a guarded
autopilot that never trades outside the rules you set.

WHAT'S IN THE APP

• COCKPIT — one screen for account equity, open risk, daily P/L and bot
  status. Everything important is visible at a glance.

• MARKETS — live quotes and charts for major FX pairs, gold and silver,
  crypto and indices, with a scanner for fresh setups.

• INTELLIGENCE — multi-timeframe technical analysis, session-aware signal
  scoring and a strategy review you can read before anything is queued.

• AUTOPILOT (Demo) — start or stop automated trading with one tap. Every
  entry passes the same gates: broker-verified position sizing, daily loss
  limit, max-drawdown cap, max open trades, allowed trading sessions and an
  emergency stop that is always one tap away.

• POSITIONS — open positions with real broker prices, close-all, and a
  trading journal that records why each trade was taken.

• SECURITY — per-device session management (see and revoke other sign-ins),
  password change with automatic sign-out everywhere else, and short-lived
  access tokens with silent refresh.

RISK PROTECTION YOU CAN'T SKIP

• Daily loss limit and maximum drawdown caps stop the bot automatically.
• Amplified entries above x1.0 require an explicit "I understand" confirmation.
• Trading sessions restrict the bot to the hours you choose.
• LIVE trading, when enabled, is hard-capped to small risk percentages.
• The emergency stop halts everything immediately.

HONEST SCOPE

TradeGuard is not financial advice, not a signal service, and not a promise
of profit. Automated execution is designed for Demo accounts; any Live
trading is strictly risk-capped and requires deliberate configuration. You
are responsible for your own trading decisions. Markets involve risk of loss.

Requires a free cTrader account. No ads. No data selling.
```

## Screenshots (capture checklist)

Spec: **phone ≥2 screenshots**, PNG, long side ≥1080 px (1080×1920 ideal),
9:16. Capture on the release build (`v0.5.8`) with a logged-in Demo account:

1. **Cockpit** — equity/risk dashboard with bot status (hero shot)
2. **Markets** — chart + scanner with live quotes
3. **Intelligence** — analysis/signal cards
4. **Autopilot panel** — bot controls with the amber risk-acknowledgement
   panel visible (differentiator!)
5. **Positions** — open trades with broker prices + journal entry
6. **Settings/Security** — Active Sessions panel + emergency stop area

Tablet (≥2,1024×1440+): optional but improves the listing.

## Content rating (IARC questionnaire guidance)

Likely outcome: **Everyone /3+** — answer honestly:

| Question | Answer |
|---|---|
| Violence, fear, horror, gross-out | None |
| Sexual content | None |
| Language | None |
| Controlled substances (drugs/alcohol/tobacco) | None |
| Gambling / games of chance | None (trading Demo is not gambling — no wagering) |
| User-generated content, chat, sharing | None |
| Location data, personal info shared between users | None |
| Monetary transactions / real-money features | App is Demo-first; declare any Live capability truthfully in the financial-disclosure questions |

If IARC asks about **financial functionality**, disclose: automated trading
execution, linked broker (cTrader) accounts, and that real-money trading is
risk-capped rather than absent.

## Data Safety form (Play Console)

| Data | Collected? | Shared? | Sold? | Deletion path |
|---|---|---|---|---|
| **Email address** (account login) | Yes | No | No | Account deletion (see below) |
| **App interactions** (settings, trading journal, session list) | Yes — stored server-side for the service to work | No | No | With account |
| **Device/other IDs**: browser `User-Agent` for session management | Yes (minimal) | No | No | With account |
| **Linked broker account info** (cTrader account id/numbers via OAuth, encrypted at rest) | Yes — required for execution | No | No | With account + disconnect broker |
| Crash logs, analytics, advertising IDs, location, contacts, photos | **No** | — | — | — |

Encryption: all traffic HTTPS/TLS; passwords hashed with scrypt; broker
tokens encrypted at rest; access tokens short-lived (1 h) with rotating
refresh.

**Account deletion:** ✓ Play-compliant in-app path — Settings → Danger
zone → Delete account (password-confirmed) calls `DELETE
/v1/auth/account`; every user-scoped row cascades from `users`. Support
email remains as a fallback.

## Draft release notes (v0.5.8 — paste into "What's new")

```
Initial release of TradeGuard — the guarded way to practice automated trading.

• Guarded Demo autopilot with hard risk gates: daily loss limit, max
  drawdown, trading sessions and a one-tap emergency stop
• Live quotes, charts and multi-timeframe analysis for FX, metals, crypto
  and indices
• Open positions with real broker prices, close-all, and a trading journal
  that records why each trade was taken
• Per-device session management, password change with sign-out-everywhere,
  and in-app account deletion
• Amplified-entry acknowledgement and risk-profile controls built in

Requires a free cTrader account. Demo-first by design; Live trading is
risk-capped. Not financial advice; markets involve risk of loss.
```

## Closed-test tester brief (paste into the tester invite / feedback page)

**What TradeGuard is:** an Android app for practising automated trading on
a **cTrader Demo** account with hard risk limits. Nothing you do in the
test can lose real money.

**Setup:** install from the closed-test link → open the app → *Create
account* (any email + password ≥ 8 characters) → you're in.

**Please try these four things (~10 minutes):**
1. **Cockpit** — check the dashboard loads (equity/risk panels).
2. **Markets + Intelligence** — open a couple of symbols, read one
   analysis card.
3. **Autopilot** — open the panel, read the risk gates (do NOT expect live
   orders; Demo only).
4. **Settings → Security** — find Active sessions and the Danger zone
   (delete-account) panel.

**Report problems via** Google Play's *Send feedback* on the test listing
(or the support email below). Note: test tracks don't show public reviews —
feedback goes through that channel only.

**Test credentials for Play review:** register normally in-app (the app
has sign-in; provide a working account in Play Console's test-credentials
field).

## Closed testing plan (new personal accounts)

If the Play Console account was created **after 2023-11-13** (personal),
production stays locked until:

- [ ] **12 testers opted in continuously for14 days** (opt-in starts the
      clock; invite alone counts for nothing; opt-out/re-opt-in restarts that
      tester's14 days)
- [ ] Then **Apply for production** from the Dashboard — answers need: what
      testers tested, engagement summary, feedback summary, changes shipped
- [ ] Review usually **≤7 days**; keep testing if engagement looks thin
- [ ] Provide **working test login credentials** in Play Console (app has
      login — required) + a feedback email on the opt-in page
- [ ] Organisation accounts and pre-2023 personal accounts are exempt —
      check what your Play Console dashboard says for your account type

Track order: **Internal testing** (smoke) → **Closed testing** (the14-day
gate) → **Production**.

## Release checklist (v0.5.8)

- [ ] Signing-key decision executed (runbook §1) — rotation is free *now*
- [ ] Backend deployed with CORS + refresh tokens +1 h TTL (runbook §2)
- [ ] Device smoke test passed (runbook §3)
- [ ] `version` / `versionCode` bumped for the release cut (currently
      `0.5.8` / `23` on main)
- [ ] `.aab` downloaded from CI (`tradeguard-android-release-aab`
      artifact) and uploaded to the Play Console track — Play only accepts
      bundles, not APKs
- [ ] Play App Signing enrolled (runbook §5) — new keystore handled by Play
- [x] Privacy policy URL live —
      `https://tradeguard-mobile.vercel.app/privacy.html`
- [ ]512×512 icon exported; feature graphic uploaded; screenshots captured
- [ ] Data Safety + content rating + target audience forms submitted
- [ ] Test credentials + feedback email added to the closed test
