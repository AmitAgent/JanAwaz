# Security review (Phase 7.4)

Date: 2026-12-20. Scope: the backend as of Phase 7.3 (commit `2fe79f3`). The frontend is a placeholder
and was not reviewed. This is a code review plus tests. It is **not** a penetration test and not a
substitute for one before public use.

## What was checked, and the result

| Area | Result |
|---|---|
| Ownership of every complaint, media, escalation and reminder query | Good. Every query filters by the logged-in user; other people's ids answer 404, same as a missing one. No endpoint takes a user id from the request. |
| OTP login | Good. Single use, 10 minute life, 5 attempts spent atomically before the check, per-contact cooldown and hourly cap, HMAC hashes, uniform answers. |
| Session tokens | Good. 32 random bytes, only the SHA-256 is stored, logout revokes, inactive users refused. |
| Approval and send hashes, idempotency, one live submission per complaint | Good. Re-checked at send time; enforced by database constraints. |
| Evidence upload | Good. Type taken from the file's first bytes, size counted while streaming, nothing left behind on failure, storage keys can only be two UUIDs, downloads are `attachment` + `nosniff`. |
| Email header injection | Good. The title is collapsed to one line (this also covers Unicode line separators); attachment names are generated, not user supplied. |
| SQL injection | Good. SQLAlchemy only, no raw SQL built from input. |
| Secrets in logs and audit events | Good. Audit events hold ids, sizes and hashes, never complaint text, notes or reasons. The only places that print a code or address are the development-only console senders. |

## Findings and what was done

| # | Finding | Severity | Status |
|---|---|---|---|
| 1 | **Two `Settings` classes** read different `.env` paths (`../.env` and `.env`), so `APP_ENV` seen by the web app could differ from the one the safety checks use. | High | Fixed: one class in `app/core/config.py`; `app/config.py` only re-exports it. |
| 2 | **An unsafe production-like start was possible** (default secret, console senders, fake AI, wildcard CORS, example DB password). Features failed closed one by one, but the server still ran. | High | Fixed: `check_startup` refuses to start when `APP_ENV` is anything but `development` and the configuration is unsafe. A misspelled name such as `prod` counts as production. |
| 3 | **No per-address limit on login.** Only per-contact limits existed, so one address could trigger SMS/email to many different contacts (cost abuse) or guess codes across many accounts. | High | Fixed: 20 requests/minute/address on `/auth/otp/request` and `/verify`. In memory, per process (see open item A). |
| 4 | **The `language` field was placed in the AI system prompt** as free text (16 characters), and the citizen's text could close the `<complaint>` tag. | Medium | Fixed: language must look like `hi` or `en-IN` (422 otherwise, and ignored inside the provider); a closing tag inside the text is neutralised. |
| 5 | **No security headers.** | Medium | Fixed: `nosniff`, `X-Frame-Options: DENY`, `no-referrer`, a `default-src 'none'` CSP, a permissions policy and HSTS outside development, on every response including errors. |
| 6 | **Interactive docs and `openapi.json` were public.** | Low | Fixed: served in development only. |
| 7 | **No request size cap.** Bodies were only limited later, per file type. | Medium | Fixed: 210 MB cap, enforced from `Content-Length` and while reading chunked bodies (413). |
| 8 | **Unlimited drafts and unlimited total storage per person.** | Medium | Fixed: 50 open drafts (429) and 2 GB of evidence per person (413). Both configurable. |
| 9 | **CORS allowed any request header.** | Low | Fixed: `Authorization`, `Content-Type`, `Idempotency-Key` only. |

## Open items (not fixed in this phase)

| # | Item | Why it matters | Suggested next step |
|---|---|---|---|
| A | The address limiter is per process. With N workers the real limit is N times higher. | Weaker flood protection. The per-contact and per-user limits in the database are exact. | Put a rate limit at the proxy or use a shared store when deploying. |
| B | `TRUST_PROXY_HEADERS` must be set correctly at deploy time. Off: every client behind a proxy shares one address. On without a proxy that overwrites `X-Forwarded-For`: a client can pick its address. | Wrong setting either blocks everyone or nothing. | Add to the deployment checklist. |
| C | Per-user rate limits (AI, speech, submissions) count audit rows, so two parallel requests can both pass the check. | Overshoot by a few calls, not a bypass. | Accept for the pilot, or use a counter row with a lock. |
| D | Uploaded PDFs are checked by their first bytes only and are attached to emails sent to authorities. A PDF can carry active content. | Receiving mail systems may flag it. | Add a malware scan before sending, and consider rendering documents to images. |
| E | The duplicate-video check is global, so "already used" reveals that someone uploaded the same file. | Very low; needs the exact file. | Accept. |
| F | Sessions last 7 days, there is no "log out everywhere" and no cleanup of old challenges and sessions. | Table growth, longer exposure of a stolen token. | Add a purge job and a revoke-all endpoint. |
| G | Complaint text goes to the AI provider and voice to the speech provider. There is no consent text in the app yet. | Privacy law and trust. | Consent screen before the first AI or voice use. |
| H | No provider callback signature check (there is no callback endpoint). | None today. | Verify signatures when the endpoint is added. |
| I | Local-disk media storage, no encryption at rest, no backup or retention policy. | Loss or exposure of evidence. | Encrypted object storage and a retention rule before the pilot. |
| J | Dependencies are only lower-bounded and nothing scans them. | Known vulnerabilities go unnoticed. | Pin versions, add `pip-audit` / `npm audit` to CI. |
| J2 | (2026-12-20) `npm audit` in `frontend/` reports 2 issues (1 high, 1 moderate) in the PostCSS bundled with Next.js 15. They concern attacker-controlled CSS and source maps; this site only builds its own CSS at build time, so it is not reachable from a visitor. The fix is Next.js 16, a breaking upgrade. The 5 issues the test runner (Vitest) and its helpers had were fixed by upgrading. | Low today; do not ignore forever. | Plan the Next.js 16 upgrade as its own PR; run `npm audit` in CI. |
| K | The live behaviour of the SMTP, AI and speech adapters is untested against real servers. | Unknown failure modes. | Test in the supervised pilot (7.5) with accounts you control. |

## How to re-check

```
cd backend && pytest -q tests/test_security.py
APP_ENV=production uvicorn app.main:app   # must refuse to start with default settings
```
