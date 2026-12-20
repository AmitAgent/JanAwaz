# JanAwaz — Project Context

Product: Independent citizen grievance assistance platform.
MVP: Bihar electricity complaints only (SBPDCL and NBPDCL).
Stack: Next.js + TypeScript, FastAPI + Pydantic, PostgreSQL.
Architecture: Modular monolith; background workers for long tasks.
Primary keys: Internal UUIDs.
Connection identifier: Unique DISCOM + normalized CA Number.
Evidence: Fresh video required per complaint; assisted alternative goes to human review.
Storage: MediaStorage adapter (local disk now, S3-compatible later).
AI: Provider adapters; AI outputs are suggestions, not authorization.
Submission: Never without explicit citizen approval; only to a verified recipient (never guessed); one idempotent send per complaint; `sent` is not the same as acknowledged.
Security: A CA Number alone never grants access to complaint history.
Aadhaar: Not required for MVP.

Current phase: Phase 7 in progress (7.1, 7.2 merged; 7.3 escalation done, pending merge); Phases 0-6 merged
Completed: Phase 0 foundation, Phase 1 database (models, migrations, services), Phase 2 connections, Phase 3 media, authentication (OTP login), Phase 4 slices 1-2 (AI adapter, complaint drafting, voice to text), Phase 5 approval (review, explicit approve, lock, reopen), Phase 6 submission (verified recipients, email adapter, preview and confirm, idempotent send, acknowledgements), Phase 7.1 verified rules file and loader, Phase 7.2 reminders (notice to the citizen only), Phase 7.3 escalation (next-level draft through the same approval and idempotent send)
Current task: none
Tests: see docs/BUILD_STATUS.md
Next task: add a first verified recipient and send one real test email (see docs/BUILD_STATUS.md), then frontend slice 2 (evidence upload and voice; slice 1 is done, see docs/phases/frontend.md) or Phase 7.5 (supervised pilot). Phase 7.4 (security review) is done; its open items are in docs/SECURITY_REVIEW.md. Before public use: real OTP provider, live-tested AI and speech keys, reviewer action for the assisted alternative, provider callback endpoint, a way to share the video
Important decisions: See docs/DECISIONS.md
