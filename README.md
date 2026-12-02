# JanAwaz (जनआवाज़)

**हर नागरिक की आवाज़, सही व्यवस्था तक।**

JanAwaz is an independent, citizen-first grievance assistance platform. It helps people describe a
problem in their own words, attach evidence, prepare a factual complaint, and send it to the right
official channel, with the citizen in control at every step.

**MVP scope:** electricity complaints in Bihar (SBPDCL and NBPDCL). The code is modular so other
departments can be added later.

> JanAwaz is not part of any government body or electricity company, and it does not promise that a
> complaint will be resolved.

## Status

The backend for the whole complaint journey, from login to sending, is built and tested. The frontend is
still a placeholder page.

| Phase | What it covers | Status |
|---|---|---|
| 0 | Repository, FastAPI, Next.js, tests and linting | Done |
| 1 | PostgreSQL, migrations, users, contacts, complaints, audit events | Done |
| 2 | Electricity connections (DISCOM + CA Number) and access rules | Done |
| 3 | Evidence upload (video, audio, documents), fresh-video rules, assisted alternative request | Done |
| Auth | Login by one-time code, bearer sessions | Done (console sender only; no real SMS/email provider yet) |
| 4 | AI drafting and voice to text through provider adapters | Slices 1-2 done. Document and video understanding and evaluation still open |
| 5 | Review, explicit approval bound to the exact content, locking, reopen | Done |
| 6 | Verified recipients, email adapter, preview and confirm, idempotent send, acknowledgements | Done |
| 7 | Verified rules, reminders, escalation, security review, supervised pilot | Slices 1-2 (verified rules, reminders) done. Escalation, security review and pilot not started |

Details and the exact checks run for each phase: [`docs/BUILD_STATUS.md`](docs/BUILD_STATUS.md).

## How a complaint moves

```mermaid
flowchart LR
    A[Draft] -->|citizen reviews and approves<br/>exact content| B[Approved<br/>locked]
    B -->|citizen reopens| A
    B -->|citizen confirms recipient<br/>and sends| C[Submitted<br/>locked for good]
    C -.->|citizen reports reply| D[Acknowledgement recorded<br/>as citizen-reported]
```

## Principles built into the code

- **Nothing is sent without the citizen's explicit approval.** Approval is tied to a hash of the exact
  text, connection and files they reviewed. If anything changes, the approval is refused.
- **AI only suggests.** Drafts and transcripts are never saved on their own, and AI cannot approve or send.
- **A CA Number alone never gives access.** Complaints are only visible to the user who owns them.
- **Recipients are never guessed.** A complaint can only go to an address a person has verified against an
  official page and added to the recipients file. The packaged file is empty.
- **Deadlines are never guessed.** A response deadline or escalation level exists only if a person verified
  it against an official page and added it to the rules file. The packaged file is empty.
- **Sending is idempotent.** One live submission per complaint, enforced by the database. The same
  `Idempotency-Key` never sends twice.
- **"Sent" is not "acknowledged".** `sent` means the email provider accepted the message. The authority's
  response is a separate, later record, and is shown as the citizen's own report.
- **Audit without personal data.** Audit events hold ids, hashes and short codes, never complaint text.
- **Providers are adapters.** Login code, AI, speech and email each sit behind a small interface. Development
  fakes work only with `APP_ENV=development`; everywhere else the app fails closed (503).

## Project layout

```text
backend/    FastAPI app (api, services, models, adapters), Alembic migrations, tests
frontend/   Next.js + TypeScript (placeholder page for now)
docs/       Project context, build status, decisions, API contract, data model, phase notes
```

The backend is a modular monolith: `app/api` (HTTP), `app/services` (rules and adapters), `app/models`
(SQLAlchemy), `migrations/` (Alembic, `0001` to `0006`).

## API overview

All endpoints except login and `/health` need `Authorization: Bearer <token>`. Another user's data is
always `404`. Full request and response details: [`docs/API_CONTRACT.md`](docs/API_CONTRACT.md).

| Area | Endpoints |
|---|---|
| Login | `POST /auth/otp/request`, `POST /auth/otp/verify`, `POST /auth/logout`, `GET /auth/me` |
| Connections | `POST /connections/validate`, `POST /connections`, `GET /connections`, `GET /connections/{id}/complaints` |
| Complaints | `POST /complaints`, `GET /complaints`, `GET /complaints/{id}`, `PATCH /complaints/{id}` |
| Evidence | `POST /complaints/{id}/media`, `GET /complaints/{id}/media`, `GET /media/{id}/content`, `DELETE /media/{id}`, `POST /complaints/{id}/evidence-exception`, `GET /complaints/{id}/evidence` |
| AI (suggestions only) | `POST /complaints/{id}/ai/draft`, `POST /media/{id}/ai/transcribe` |
| Approval | `GET /complaints/{id}/review`, `POST /complaints/{id}/approve`, `POST /complaints/{id}/reopen` |
| Submission | `GET /complaints/{id}/submission-preview`, `POST /complaints/{id}/submissions`, `GET /complaints/{id}/submissions`, `POST /complaints/{id}/acknowledgements` |
| Reminders | `GET /reminders`, `GET /complaints/{id}/reminders` |

## Run locally

You need Python 3.11+, Node.js, and Docker (for PostgreSQL).

1. Start PostgreSQL 16:

   ```bash
   docker run -d --name janawaz-db -p 5433:5432 \
     -e POSTGRES_USER=janawaz -e POSTGRES_PASSWORD=janawaz -e POSTGRES_DB=janawaz postgres:16
   ```

2. Copy the settings file (never commit `.env`). The backend reads `backend/.env` for the database, login,
   AI, email and recipients, and the repo-root `.env` for CORS, so copy the example to both:

   ```bash
   cp .env.example backend/.env
   cp .env.example .env
   ```

3. Start the backend:

   ```bash
   cd backend
   python3 -m venv .venv && source .venv/bin/activate
   pip install -e ".[dev]"
   alembic upgrade head
   uvicorn app.main:app --reload
   # http://127.0.0.1:8000/health  and  http://127.0.0.1:8000/docs
   ```

4. Start the frontend (in another terminal):

   ```bash
   cd frontend
   npm install
   npm run dev
   # http://localhost:3000
   ```

With `APP_ENV=development` the login code and the outgoing complaint email are only printed in the backend
log. Nothing real is sent.

## Configuration

Copy `.env.example` and see the comments in it. The main settings:

| Setting | Purpose |
|---|---|
| `APP_ENV` | `development` allows the fake adapters. Anything else needs real ones. |
| `DATABASE_URL` | PostgreSQL connection |
| `AUTH_SECRET` | Signs login codes. Must be a long random value outside development |
| `AI_PROVIDER`, `AI_API_KEY`, `AI_MODEL` | Complaint drafting (`fake` or `anthropic`) |
| `SPEECH_PROVIDER`, `SPEECH_API_KEY`, `SPEECH_BASE_URL` | Voice to text (`fake` or `openai_whisper`; any Whisper-compatible server) |
| `EMAIL_SENDER`, `EMAIL_FROM`, `EMAIL_REPLY_TO`, `SMTP_*` | Sending complaints (`console` or `smtp`) |
| `RECIPIENTS_FILE` | JSON file of verified official recipients (default: the empty packaged file) |
| `RULES_FILE` | JSON file of verified response deadlines and escalation levels (default: the empty packaged file) |
| `MEDIA_ROOT` | Where evidence files are stored (local disk for now) |

### Adding a verified recipient

Nothing can be sent until a person adds a recipient they have checked on an official page. Each entry needs
`id`, `discom`, `categories` (`["*"]` or a list), `name`, `email`, `official_source_url` (https),
`verified_on`, `verified_by` and `active: true`. Entries that are incomplete are ignored. The format and
the rules are in [`docs/DECISIONS.md`](docs/DECISIONS.md) (Phase 6). For testing only, an entry with
`"test_only": true` works when `APP_ENV=development`.

### Sending reminders

A reminder is a notice to the citizen that a verified response time has passed. It never contacts an
authority. Nothing runs on its own yet: run the job by hand or from cron.

```bash
cd backend && source .venv/bin/activate
python -m app.jobs.send_reminders --dry-run   # lists what would be reminded, changes nothing
python -m app.jobs.send_reminders             # creates the reminders and emails the citizens
```

With no verified rule in the rules file, no reminder is ever created. Details are in
[`docs/DECISIONS.md`](docs/DECISIONS.md) (Phase 7).

## Checks

```bash
cd backend && pytest -q && ruff check . && ruff format --check .
cd frontend && npm run lint && npm run typecheck && npm run build
```

## Documentation

- [`docs/PROJECT_CONTEXT.md`](docs/PROJECT_CONTEXT.md): short summary of the project rules
- [`docs/BUILD_STATUS.md`](docs/BUILD_STATUS.md): what is done, what was checked, what is next
- [`docs/DECISIONS.md`](docs/DECISIONS.md): choices made and assumptions to revisit
- [`docs/API_CONTRACT.md`](docs/API_CONTRACT.md): every endpoint
- [`docs/DATA_MODEL.md`](docs/DATA_MODEL.md): tables and database rules
- [`docs/phases/`](docs/phases/): notes for each phase

## Before public use

Not built or not yet checked in real conditions:

- A real SMS or email provider for login codes
- A first verified recipient, and a real test through a live SMTP account
- Live tests of the AI and speech providers, and Hindi quality on real recordings
- A reviewer action for the assisted alternative (for citizens who cannot record video)
- A provider callback endpoint for delivery and bounce events, and reading inbound replies
- A way to share the evidence video with the authority (only documents are attached to the email today)
- Frontend screens for review, approval, sending and tracking
- Phase 7.4-7.5: a security review and a supervised pilot; first verified level-2 rule and recipient
  (escalation is built but refuses to work until a person adds them), reminders for levels above 1
- Consent and privacy text in the interface: complaint text goes to the AI provider, and voice recordings go
  to the speech provider
