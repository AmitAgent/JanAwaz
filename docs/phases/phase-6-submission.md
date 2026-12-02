# Phase 6 - Submission

Goal (from the roadmap): verified recipient, submission adapter, email, acknowledgements. Milestone:
a test submission is traceable and idempotent.

Flow: `GET /complaints/{id}/submission-preview` -> citizen reads who it goes to and what goes with it ->
`POST /complaints/{id}/submissions` with `Idempotency-Key`, the `send_hash` and `confirm: true` -> the
complaint is `submitted` and locked -> later the citizen can report the authority's reply with
`POST /complaints/{id}/acknowledgements`.

Before anything can be sent, a person must add a verified recipient to the recipients file
(`backend/app/data/recipients.json`, or the file named by `RECIPIENTS_FILE`). The packaged file is empty on
purpose. See `docs/DECISIONS.md` (Phase 6) for the fields and the rules.

Not in this phase: the frontend screens, a public provider-callback endpoint, reading inbound replies,
reminders and escalation (Phase 7), and the reviewer action for the assisted alternative.
