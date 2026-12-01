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
- [ ] Link/list endpoints: waiting for authentication (login/OTP)

Checks (2026-11-20): `pytest -q` 35 passed; ruff check and format clean; `0002` upgrade, downgrade
and re-upgrade verified on PostgreSQL 16.

## Phase 3 — Media: DONE (pending PR merge)

- [x] 3.1 `media_assets` and `evidence_exceptions` tables, migration `0003`
- [x] 3.2 Storage adapter (local disk) with atomic writes and safe keys
- [x] 3.3 Upload validation: sniffed type, size and count limits, no leftovers on failure
- [x] 3.4 Fresh-video rules: capture time after complaint start, same video cannot be reused
- [x] 3.5 Assisted alternative request (human review itself comes later)
- [x] 3.6 Endpoints: upload, list, download, delete, evidence-exception, evidence summary
- [x] 3.7 Tests and docs (DATA_MODEL, API_CONTRACT, DECISIONS)
- [ ] Endpoints answer 401 for everyone until authentication (login/OTP) replaces `get_current_user_id`

Checks (2026-12-01): `pytest -q` 54 passed; ruff check and format clean; `0003` upgrade and downgrade
verified on SQLite; PostgreSQL SQL rendered offline and the partial unique index looks right.
`0003` not yet run against a live PostgreSQL 16: do `alembic upgrade head` on the dev database.

## Next task

Authentication (login/OTP), which switches on the Phase 2 link endpoints and the Phase 3 media
endpoints. Then Phase 4 (AI), see `docs/phases/phase-4-ai.md`.
