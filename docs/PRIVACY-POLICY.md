# TradeGuard Privacy Policy

**Effective date:** 2026-12-10
**Applies to:** the TradeGuard mobile/web application and its API
(`tradeguard-api.fastapicloud.dev`).

This policy explains what TradeGuard collects, why, and what control you
have. TradeGuard is a trading-technology tool; it is not a bank, broker, or
advertiser.

## Information we collect

**1. Account information (required to use the service)**
- Email address and display name you provide at registration.
- A password, stored only as a salted scrypt hash (we cannot read it).
- Per-device session records: a random session identifier, your browser or
  app `User-Agent`, and sign-in / last-used timestamps. These power the
  "Active sessions" list and revocation in Settings.

**2. Trading configuration and activity (required for the service to work)**
- Bot settings, risk limits, trading-session windows, risk-profile
  acknowledgements, and your trading journal entries.
- Audit events (for example sign-outs, password changes, and security
  events).

**3. Linked broker information (only if you connect cTrader)**
- Broker OAuth tokens (access/refresh) and your selected cTrader account
  identifier/environment. Tokens are encrypted at rest and used solely to
  place and manage **your** orders and read **your** account state
  (equity, positions, balance).

**4. Technical data**
- No advertising identifiers, no location data, no contacts, no photo or
  microphone access, and **no third-party analytics or advertising
  SDKs**. Crash diagnostics are kept on your device unless you send them
  to support yourself.

## How we use information

- To provide, secure, and personalise the service (login, sessions,
  settings sync, bot operation).
- To enforce your own risk controls (loss limits, drawdown caps,
  emergency stop).
- To authenticate API requests (short-lived access tokens with rotating
  refresh tokens) and to revoke sessions you sign out of.
- To meet legal obligations and prevent abuse.

## What we do NOT do

- We do **not** sell or rent your personal information.
- We do **not** share your data with advertisers or data brokers.
- We do **not** use your data for advertising profiling.
- We do **not** guarantee trading outcomes; nothing in the app is
  financial advice.

## Storage and security

- All communication with the API uses TLS (HTTPS/WSS).
- Passwords are hashed with scrypt; broker tokens are encrypted at
  rest.
- Access tokens expire quickly (default1 hour) and are renewed by
  rotating refresh tokens; sessions can be revoked from Settings or by
  signing out everywhere.
- Database: PostgreSQL, accessed only by the backend service.

## Retention

- Account and trading data: kept while your account exists.
- Active session records: shown for the last30 days; deleted when the
  account is deleted or you sign out everywhere.
- Refresh-token state: expires after30 days of inactivity.
- Security/audit events: retained as needed for abuse prevention.

## Your choices and rights

- **View and revoke sessions:** Settings → Active sessions.
- **Change password:** Settings (signs out other devices).
- **Delete your account:** in-app — Settings → **Danger zone → Delete
  account**. Confirm with your password and the account plus all
  associated data (sessions, settings, journal, trades, broker
  connections) are permanently removed immediately. You can also email
  the support address below with the account email and the subject
  "Delete my account".
- **Disconnect your broker:** revoke access from cTrader's side and/or
  remove the connection in the app; stored broker tokens then become
  unusable.

## Children

TradeGuard is not directed at children under13 (or the minimum age in
your country) and does not knowingly collect their data.

## Changes

We may update this policy; the effective date above will change and the
current version always lives in the project repository
(`docs/PRIVACY-POLICY.md`).

## Contact

Support / privacy requests: **[insert your support email here]**
Project repository: `Geekyacedigitalhub/tradeguard-mobile`
