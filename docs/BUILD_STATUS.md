# Build Status

## Phase 0 — Foundation: DONE

- [x] 0.1 Repository skeleton + README
- [x] 0.2 FastAPI backend, `/health`
- [x] 0.3 Next.js frontend, simple JanAwaz page
- [x] 0.4 `.env.example`, `.env` gitignored
- [x] 0.5 pytest + ruff (backend), eslint + tsc + build (frontend)

## Phase 1 — Database foundation: DONE

- [x] 1.1 Database connection (`DATABASE_URL`, settings, SQLAlchemy session)
- [x] 1.2 Models: user, contact method, complaint, audit event
- [x] 1.3 Alembic setup + initial migration `0001_initial_foundation`
- [x] 1.4 Services: complaints, audit logging
- [x] 1.5 Tests: models and migrations
- [x] 1.6 `alembic upgrade head` verified against PostgreSQL 16 (Docker, port 5433)

Checks run on the dev machine (2026-11-20):

- backend: `pytest -q` 9 passed; `ruff check .` and `ruff format --check .` clean
- migration: `0001` applied to a fresh Postgres 16; tables users, contact_methods, complaints, audit_events created
- frontend: not re-run in Phase 1

Merged in PR #1 (`feature/phase-1-database`).

## Phase 2 — Connections: DONE

- [x] 2.1 `connections` and `user_connections` tables, `complaints.connection_id`, migration `0002`
- [x] 2.2 CA Number normalization and validation
- [x] 2.3 Services: link/find connection, own complaints per connection, audit events
- [x] 2.4 Access rule: CA Number alone grants nothing; links expose only the user's own complaints
- [x] 2.5 `POST /connections/validate` (stateless)
- [x] 2.6 Tests and docs (DATA_MODEL, API_CONTRACT, DECISIONS)
- [x] Link/list endpoints (added with authentication, see below)

Checks (2026-11-20): `pytest -q` 35 passed; ruff check and format clean; `0002` upgrade, downgrade
and re-upgrade verified on PostgreSQL 16.

## Phase 3 — Media: DONE

- [x] 3.1 `media_assets` and `evidence_exceptions` tables, migration `0003`
- [x] 3.2 Storage adapter (local disk) with atomic writes and safe keys
- [x] 3.3 Upload validation: sniffed type, size and count limits, no leftovers on failure
- [x] 3.4 Fresh-video rules: capture time after complaint start, same video cannot be reused
- [x] 3.5 Assisted alternative request (human review itself comes later)
- [x] 3.6 Endpoints: upload, list, download, delete, evidence-exception, evidence summary
- [x] 3.7 Tests and docs (DATA_MODEL, API_CONTRACT, DECISIONS)
- [x] Endpoints now work: `get_current_user_id` is real (see Authentication)

Checks (2026-12-01): `pytest -q` 54 passed; ruff check and format clean; `0003` upgrade and downgrade
verified on SQLite; PostgreSQL SQL rendered offline and the partial unique index looks right.
`0003` was later applied to PostgreSQL 16 (2026-12-02, see Authentication).

## Authentication (login by one-time code): DONE (merged in PR #6)

- [x] A.1 `otp_challenges` and `auth_sessions` tables, migration `0004`
- [x] A.2 Contact normalization (lowercase email, E.164 mobile, bare Indian numbers get +91)
- [x] A.3 OTP: 6 digits, single use, 10 min, 5 attempts, 60 s resend cooldown, 5 requests/hour/contact
- [x] A.4 Sender adapter; console sender for development only, fails closed elsewhere (503)
- [x] A.5 Bearer-token sessions (7 days), logout revokes; real `get_current_user_id`
- [x] A.6 Endpoints: `/auth/otp/request`, `/auth/otp/verify`, `/auth/logout`, `/auth/me`
- [x] A.7 Phase 2 endpoints: `POST/GET /connections`, `GET /connections/{id}/complaints`
- [x] A.8 Minimal `POST/GET /complaints`, `GET /complaints/{id}` so drafts exist for media
- [x] A.9 Tests and docs
- [ ] A real SMS/email provider (only the console sender exists)
- [ ] Per-IP rate limiting (only per-contact today)

Checks (2026-12-02): `pytest -q` 104 passed; ruff check and format clean. Migrations `0001`-`0004`
applied, `0004` downgraded and re-applied on PostgreSQL 16 (this also covers `0003`, which had only
been run on SQLite). Live run of the server on PostgreSQL: login, link connection, create complaint,
upload document, logout, and old token refused.

## Phase 4 - AI, slice 1 (provider adapter + complaint drafting): DONE (merged in PR #7)

- [x] 4.1 `AiProvider` interface, `FakeProvider` (development only), `AnthropicProvider`
- [x] 4.2 Validated `DraftSuggestion`; unknown categories become `other`
- [x] 4.3 `POST /complaints/{id}/ai/draft` (suggestion only, nothing saved)
- [x] 4.4 `PATCH /complaints/{id}` (citizen edits own draft; the accept step)
- [x] 4.5 Ownership, input limit (5000 chars), 20 AI requests/hour/user, audit without text, fail closed
- [x] 4.6 Tests and docs
- [ ] 4.7-4.10 voice to text, document and video understanding, evaluation (see `docs/phases/phase-4-ai.md`)
- [ ] The real provider has been tested against a mocked server only, never against the live API

Checks (2026-12-02): `pytest -q` 143 passed; ruff check and format clean. No schema change, so no new
migration. Live run on PostgreSQL 16: login, Hindi draft suggestion, accept via PATCH, audit rows.

## Phase 4 - AI, slice 2 (voice to text): DONE (merged in PR #8)

- [x] 4.7 `SpeechProvider` adapter, `FakeSpeechProvider` (development only), `OpenAIWhisperProvider`
- [x] `POST /media/{id}/ai/transcribe` (own audio only; saves nothing; text cut to 5000 characters)
- [x] 10 transcriptions/hour/user (failed calls count), audit holds provider and file size only, fail closed
- [x] Tests and docs
- [ ] The Whisper adapter has been tested against a mocked server only, never a live one
- [ ] Hindi quality and the Maithili/Bhojpuri/Magahi question need real recordings (see 4.10)

Checks (2026-12-02): `pytest -q` 164 passed; ruff check and format clean. No schema change, so no new
migration. Live run on PostgreSQL 16: audio upload, transcript, language override, document refused,
audit rows.

## Phase 5 - Approval: DONE (merged in PR #9)

- [x] 5.1 `complaints.status` gains `approved`; `approved_at` and `approved_hash` columns, migration `0005`
- [x] 5.2 Database rule: an approved complaint must carry `approved_at` and `approved_hash`
- [x] 5.3 `GET /complaints/{id}/review`: what would be sent, what is missing, and the `review_hash`
- [x] 5.4 `POST /complaints/{id}/approve`: needs `confirm: true` and the `review_hash` the citizen reviewed
- [x] 5.5 Readiness: connection, category, title (5+ chars), description (20+ chars), evidence rule met
- [x] 5.6 Approved complaints are locked (edits, uploads, deletes, assisted-alternative requests refused)
- [x] 5.7 `POST /complaints/{id}/reopen`: back to draft; the approval must be given again
- [x] 5.8 Audit events `complaint.approved` (hash only) and `complaint.reopened`; tests and docs
- [ ] Submission itself is Phase 6: nothing is sent anywhere yet, and there is no `submitted` status
- [ ] Frontend: no review or approve screen yet

Checks (2026-12-02): `pytest -q` 191 passed; ruff check and format clean. `0005` upgraded,
downgraded and re-upgraded on PostgreSQL 16 with an existing draft in the table: the draft survived,
`approved` without proof was refused by the database, and downgrade restored the exact `0004`
constraint name. Live run of the server on PostgreSQL: not-ready refused, stale hash refused (409),
`confirm: false` refused (422), approve, edit and upload refused after approval (409), reopen, edit
again, audit rows. Frontend not touched, so not run.

## Phase 6 - Submission: DONE (merged in PR #10)

- [x] 6.1 Recipients file: verified, versioned, fail closed; the packaged file is empty (`recipients.py`)
- [x] 6.2 Email adapter: `ConsoleEmailSender` (development only) and `SmtpEmailSender`, fail closed (503)
- [x] 6.3 `complaints.status` gains `submitted`; tables `submissions` and `submission_events`; migration `0006`
- [x] 6.4 `GET /complaints/{id}/submission-preview`: recipient, attachment manifest, blockers, `send_hash`
- [x] 6.5 `POST /complaints/{id}/submissions`: needs `Idempotency-Key`, `send_hash` and `confirm: true`;
      re-checks approval, evidence and content hash; `pending` row committed before sending; one live
      submission per complaint (database rule); the same key never sends twice
- [x] 6.6 Email carries a case reference, says who JanAwaz is, attaches documents (not videos)
- [x] 6.7 `GET /complaints/{id}/submissions` and `POST /complaints/{id}/acknowledgements`
      (citizen-reported); provider events in the service (`record_provider_event`)
- [x] 6.8 Audit events without text, 5 attempts/hour/user, tests and docs
- [ ] No verified recipient has been added: a person must check a real address against an official page
- [ ] `SmtpEmailSender` has been tested against a mocked SMTP server only, never a live one
- [ ] No provider callback endpoint (delivered/bounced) and no reading of inbound replies
- [ ] A `pending` submission left by a crash needs a manual check (no reconcile step)
- [ ] Frontend: no preview, send or tracking screens

Checks (2026-12-02): `pytest -q` 275 passed; ruff check and format clean. `0006` upgraded, downgraded
and re-upgraded on PostgreSQL 16 with an approved complaint in the table: it survived, `submitted`
without proof was refused, a second live submission was refused by the unique index, a reused
idempotency key was refused, and failed attempts next to a live one were allowed. Live run of the server
on PostgreSQL with the development email sender: login, link connection, create complaint, upload video
and bill, approve, preview, submit (201, one email), same key again (200, no second email), new key after
sending (409), acknowledgement, list, reopen refused (409), audit rows. Frontend not touched, so not run.

## Phase 7 - Verified rules, reminders, escalation, pilot: IN PROGRESS

- [x] 7.1 Rules file and loader: verified, fail closed, empty by default (`services/rules.py`,
      `data/rules.json`, `RULES_FILE`); `resolve_rule`, `escalation_chain`, `Rule.due_at`; no database change
- [ ] 7.1 No verified rule has been added: a person must check each deadline against an official page
- [x] 7.2 Reminders: `reminders` table, migration `0007`; `services/reminders.py`; job
      `python -m app.jobs.send_reminders [--dry-run]`; `GET /reminders`, `GET /complaints/{id}/reminders`
- [ ] 7.2 Nothing runs the job on a schedule; no real SMS (mobile-only citizens get the in-app notice only);
      no reconcile step for a reminder left `pending` by a crash; frontend has no reminder screen
- [x] 7.3 Escalation: `escalations` table, `submissions.level` / `escalation_id`, migration `0008`;
      `services/escalation.py`; recipients gain `level`; `GET .../escalation-eligibility`, create / read / edit
      note / approve / reopen, `GET /escalations/{id}/submission-preview`, `POST /escalations/{id}/submissions`
- [ ] 7.3 No verified level-2 rule or recipient has been added: a person must check each against an official page
- [ ] 7.3 No reminders for levels above 1; no "unhappy with a reply" path (a recorded reply blocks escalation);
      the escalation email wording is a first draft that someone who knows DISCOM offices should read;
      no frontend screens; a `pending` escalation submission left by a crash needs a manual check
- [x] 7.4 Security review: code review of the backend, findings and open items in `docs/SECURITY_REVIEW.md`.
      Fixed: one `Settings` class; refuse to start unsafe outside development; per-address login limit;
      AI language and delimiter fencing; security headers; docs off outside development; 210 MB request cap;
      50 drafts and 2 GB evidence per person; narrower CORS. No migration.
- [ ] 7.4 Open: per-process address limiter, proxy header setting, malware scan of PDFs, consent text, encrypted
      storage and retention, dependency scanning, purge of old sessions (see the review, items A-K); not a penetration test
- [ ] 7.5 Supervised pilot (runbook, feature flag, monitoring)

Checks 7.1: `pytest -q` 319 passed (44 new, `tests/test_rules.py`); ruff check and format clean. No
migration and no endpoint in that slice.

Checks 7.2 (2026-12-02): `pytest -q` 347 passed (28 new: service, API, job, migration); ruff check and
format clean. `0007` upgraded, downgraded and re-upgraded on PostgreSQL 16 with a submitted complaint in
the table: it survived; a second reminder for the same complaint and level, a bad `email_status` and
`level` 0 were all refused by the database. Live run of the job on PostgreSQL with the development email
sender: empty rules file (1 considered, no reminder), dry run (would remind 1, nothing written), real run
(1 reminder, 1 email to the citizen's verified address), run again (already reminded, no second email),
audit rows with ids only. Frontend not touched, so not run.

Checks 7.3 (2026-12-02): `pytest -q` 415 passed (68 new: service, API, migration, recipients); ruff check
and format clean. `0008` upgraded, downgraded and re-upgraded on PostgreSQL 16 with a submitted complaint in
the table: it survived as level 1; a duplicate escalation level, level 1 or 6, an approved escalation without
proof, a level-2 submission without an escalation, a level-1 submission pointing at one, a second live
submission for the same level were all refused; a live level-2 row next to the live level-1 row and failed
level-2 attempts were allowed; the downgrade deleted the escalation data and kept the first complaint.
NOT run: a live server run (login to send) on PostgreSQL, and the frontend (not touched).

Checks 7.4 (2026-12-20): `pytest -q` 447 passed (32 new, `tests/test_security.py`); ruff check and format
clean. Live run: `APP_ENV=production` with default settings refuses to start; development server sends the
security headers; the 21st login request within a minute from one address gets 429. Not run: PostgreSQL
(no schema change), the frontend (not touched).

## Frontend slice 1 (foundation, login, dashboard, complaint editor): DONE (not yet merged)

- [x] API client (`lib/api.ts`), Hindi and English text (`lib/messages.ts`, `lib/i18n.tsx`), login state (`lib/auth.tsx`)
- [x] `/login` by one-time code (mobile or email, resend countdown, errors in the citizen's language)
- [x] `/dashboard`: add an electricity connection, list connections and complaints
- [x] `/complaints/new` and `/complaints/[id]`: draft, "Help me write it" (AI suggestion fills the form; Save is the PATCH), locked view for approved or sent
- [x] Slice 2, PR 1: evidence section on the draft page (evidence status, document upload, list, remove). Documents only: PDF, JPG, PNG, 15 MB each, 10 per complaint
- [x] Slice 2, PR 2: live video recording (camera only, 5 minutes, face frame and light warning, video cannot be deleted; backend refuses video deletion, video cap 60 MB)
- [x] Slice 2, PR 2b: assisted-alternative request screen (citizen side; no reviewer action exists yet, so requests stay waiting)
- [x] Slice 2, PR 3: voice to text for the first box (record, transcribe, delete the audio; fake speech provider in development)
- [ ] Slice 2, next PRs: review and approve
- [ ] Review and approve, preview and send, reminders and escalation screens (slices 3-5, `docs/phases/frontend.md`)
- [ ] Hindi text needs a native-speaker review; pages not yet checked on a real phone or with a screen reader

Checks (2026-12-20): `npm run lint`, `npm run typecheck`, `npm test` (20 passed), `npm run build` clean. Real run:
Next production server answered 200 on every page with the security headers; browser preflight from
`http://localhost:3000` accepted; the real backend (development adapters, SQLite) driven through `lib/api.ts`:
unauthenticated 401, bad contact 422, wrong code 400, login, bad CA Number 422, link, draft, AI suggestion,
save, plain-language-code rule 422, unknown complaint 404, logout then 401. Not run: PostgreSQL, a browser.

## Frontend slice 5 (replies, reminders, escalation screens): built, not yet merged

- [x] Screens and Hindi/English text; see `docs/phases/frontend.md`
- [ ] Not run in a browser or against a live backend; escalation stays blocked until verified rules and recipients exist

## Assisted-alternative review: built

- [x] Operator command `python -m app.jobs.review_exceptions list|approve|reject` (no web reviewer screen or accounts)
- [ ] The citizen is not notified of the decision; they see it when they open the complaint

## Next task

Frontend slice 2 (evidence upload and voice). Phase 7.5 (supervised pilot: runbook, feature flag, monitoring) needs the first verified recipient and rule. Add a first verified recipient (after checking it on an official page), then send one real test message
through a real SMTP account to an inbox you control. After that: Phase 7 (verified rules, reminders,
escalation, security review, supervised pilot), the frontend screens for review, approve and send, or
Phase 4 slice 3 (document or video understanding) and the evaluation work (4.10).
Also open: a real OTP provider, live-tested AI and speech keys, a reviewer action for the assisted
alternative, a provider callback endpoint, and a way to share the video with the authority, before public use.
