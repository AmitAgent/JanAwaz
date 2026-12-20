# Decisions

- Phase 0: no AI, Redis, object storage, or cloud deployment (per plan).
- Backend tooling: pytest + ruff (lint and format). Config via pydantic-settings.
- Frontend tooling: Next.js App Router, TypeScript, ESLint, `tsc --noEmit`.
- Phase 2: a connection is unique on (DISCOM, normalized CA Number). Only the normalized value is stored.
- Phase 2: users claim connections through a `user_connections` link table (many users per connection).
- Phase 2: a CA Number alone never grants access. Linking a connection shows the user only their own
  complaints on it, never anyone else's. Complaints may only use a connection their user has linked.
- Phase 2: CA Number rule is generic for now (5-20 letters/digits after removing spaces and separators).
  Tighten per DISCOM in `app/services/ca_number.py` once real formats are confirmed.
- Phase 2: no link/list endpoints yet because there is no authentication. Taking a user id from the
  request body would be unsafe. They follow with login/OTP.
- Phase 3: the Phase 3 plan text was not in the repo (phase file is a stub), so the following were
  assumed and should be corrected if the plan says otherwise: formats, size and count limits (above),
  capture-time rule for video, and that the assisted alternative is a request record only.
- Phase 3: storage is behind a `MediaStorage` adapter. Local disk (`MEDIA_ROOT`) for now, S3-compatible
  later. Storage keys are `<complaint uuid>/<asset uuid>`; user filenames never reach disk or the database.
- Phase 3: file type is decided from the file's first bytes, not the client's Content-Type or filename.
  Files are served only to their owner, as attachments, with `nosniff`.
- Phase 3: "fresh video" is enforced as far as a server can: the video must carry a recording time that is
  after the complaint was started and not in the future, and the same video bytes (SHA-256) can be evidence
  for only one complaint. The recording time is claimed by the client and cannot be proven server-side.
  Deleting a draft's video frees its hash, which is acceptable because that draft was never submitted.
- Phase 3: authentication does not exist yet, so media endpoints depend on a placeholder
  `get_current_user_id` that always answers 401. The login/OTP work replaces it. Nothing takes a user id
  from the request.
- Phase 3: Starlette buffers multipart uploads to a temp file before the handler runs, so the size limit is
  enforced after receipt. Set a request-size limit at the reverse proxy before any public deployment.
- Phase 3: no virus scanning, transcoding or thumbnails yet. AI use of media is Phase 4.
- Auth: login is by one-time code to an email or mobile number; no passwords. The first successful
  login creates the account. Aadhaar is not involved.
- Auth: codes are 6 digits, single use, valid 10 minutes, 5 attempts, 60 s between requests, 5 requests
  per hour per contact. These numbers are assumptions (the plan text is not in the repo); change them in
  `app/core/config.py`.
- Auth: the attempt counter is spent with an atomic UPDATE before the code is compared, so parallel
  guesses cannot exceed the limit. Every verify failure (wrong, expired, used, locked, unknown contact,
  inactive user) returns the same 400 message.
- Auth: contacts and codes are stored in `otp_challenges` only as HMAC-SHA256 hashes keyed by
  `AUTH_SECRET`. Session tokens are 32 random bytes; only their SHA-256 is stored. `contact_methods.value`
  stays plaintext because we must send to it; encrypting it at rest is still open.
- Auth: sessions are opaque bearer tokens in the `Authorization` header (7 days), not cookies. This avoids
  CSRF, but the frontend must keep the token somewhere (memory or sessionStorage); revisit httpOnly cookies
  if XSS risk is a concern.
- Auth: outside `APP_ENV=development` the app refuses to issue codes unless `AUTH_SECRET` is 32+ random
  characters and a real sender is configured. The console sender (prints the code to the server log)
  is development only. No real SMS/email provider exists yet.
- Auth: `POST /auth/otp/request` answers 202 whether or not the contact has an account. A 429 only
  reflects that contact's own request history, so it reveals nothing about accounts.
- Auth: not done yet: per-IP rate limiting (put it at the reverse proxy or add later), session listing
  and "log out everywhere", cleanup of old challenges and sessions.
- Auth: complaint endpoints were added minimally (create draft, list, get) because media upload needs a
  draft to exist. Submission and approval stay in Phases 5-6. Another user's complaint or connection is 404.
- Phase 4: the phase plan was not in the repo (stub), so slice 1 was chosen as: provider adapter +
  complaint drafting. Recorded in `docs/phases/phase-4-ai.md`.
- Phase 4: `AiProvider` adapter like `MediaStorage`. `FakeProvider` is allowed in development only;
  outside it the API answers 503 unless `AI_PROVIDER=anthropic` and `AI_API_KEY` are set (fail closed).
- Phase 4: AI never writes. `POST .../ai/draft` returns a suggestion and saves nothing; the citizen saves
  their own version with `PATCH /complaints/{id}`. The AI cannot change status, connection or evidence.
- Phase 4: the citizen's text is untrusted. It is sent inside `<complaint>` tags with an instruction not to
  follow it, and the model's reply is parsed and validated: unknown categories become `other`, fields are
  clamped, and nothing in the reply triggers any action.
- Phase 4: the system prompt forbids inventing facts, and `missing_details` asks the citizen for what is
  missing instead of guessing. The citizen must still read what they save.
- Phase 4: privacy. The complaint text (which may contain names, addresses, phone numbers) is sent to the
  AI provider. Tell citizens this and get consent in the UI before public use. Audit events hold the
  provider name and text length only.
- Phase 4: limits are assumptions: 5000 input characters, 20 AI requests per user per hour (failed calls
  count). The limit counts `ai.draft_requested` audit rows, so no new table was needed.
- Phase 4: complaint categories are an assumed list (`app/services/complaint_categories.py`): no_power,
  voltage_fluctuation, billing, meter, transformer, line_damage, new_connection, safety_hazard, other.
  Replace with the real DISCOM categories when known. Category stays a plain string column.
- Phase 4: default model name `claude-sonnet-5-5` (set `AI_MODEL`). The Anthropic adapter is tested with a
  mocked HTTP server only; run one real call with a real key before relying on it.
- Phase 4: `httpx` moved from dev to runtime dependencies (the Anthropic adapter uses it).
- Phase 4 slice 2: a transcript is a suggestion like a draft. `POST /media/{id}/ai/transcribe` returns the
  text and saves nothing. The intended flow is audio -> transcript -> `ai/draft` -> citizen `PATCH`; the
  citizen reads and can correct the text at each step.
- Phase 4 slice 2: `SpeechProvider` adapter like the other adapters. `FakeSpeechProvider` is development
  only; `OpenAIWhisperProvider` talks to any Whisper-compatible `/audio/transcriptions` server
  (`SPEECH_BASE_URL`), so a self-hosted server can replace the hosted one. Fail closed (503) otherwise.
- Phase 4 slice 2: default language is Hindi (`SPEECH_DEFAULT_LANGUAGE=hi`), overridable per request. Whisper
  does not reliably support Maithili, Bhojpuri or Magahi, so those need an evaluation on real recordings
  and probably another provider. The language list of the first users was not given: Hindi-first is an
  assumption.
- Phase 4 slice 2: privacy. The citizen's voice recording is sent to the speech provider. Voice is personal
  data: get consent in the UI first, and prefer a provider or region that fits your data rules. Audit
  events hold the provider name and file size only.
- Phase 4 slice 2: 10 transcriptions per user per hour (assumption, counted from `ai.transcribe_requested`
  audit rows, failed calls included). The transcript is cut at 5000 characters (the drafting limit) and
  flagged `truncated`. The whole file is read into memory (at most 25 MB, the audio upload limit).
- Phase 4 slice 2: no transcript is stored. If transcripts must be kept (for example as evidence or for
  review), that needs a table, a retention rule and a consent decision first.
- Phase 5: the plan file was a stub, so the scope was chosen from the project rules: review, explicit
  approval, lock, reopen. Submission is Phase 6 and is not built; there is no `submitted` status yet.
- Phase 5: approval is bound to content. `GET .../review` returns a `review_hash` (SHA-256 over the
  connection, category, title, description, each attached file's content hash and the assisted-alternative
  reason). `POST .../approve` must send that same hash plus `confirm: true`. If anything changed since the
  citizen looked, it answers 409 and approves nothing. So the citizen approves what they saw, never newer text.
- Phase 5: approval needs a complete complaint: a linked connection, a category from the list, a title of
  at least 5 characters, a description of at least 20 characters, and the evidence rule met (a fresh video,
  or an approved assisted alternative). The 5 and 20 character minimums are assumptions. A citizen whose
  assisted alternative is still pending review cannot approve yet; that is intended, and it means a reviewer
  action is needed before that path works end to end. The evidence rule is checked at approval so the citizen
  approves the complete package; Phase 6 should check it again at submission.
- Phase 5: the reviewer's decision on the assisted alternative is deliberately not part of the hash. It is a
  condition for approval, not something the citizen wrote, so a later reviewer approval does not force a
  second review.
- Phase 5: approved complaints are locked by the checks that already existed (edit, upload, delete and
  assisted-alternative request all require `draft`). The database also refuses `approved` without
  `approved_at` and `approved_hash`.
- Phase 5: `POST .../reopen` returns an approved complaint to draft and clears the proof. It was added so a
  citizen who spots a mistake after approving is not stuck. Approval must be given again, and it only works
  from `approved`, so once Phase 6 adds `submitted` a sent complaint cannot be reopened.
- Phase 5: AI cannot approve. Nothing automated calls `approve`; the AI endpoints save nothing and never
  touch status (tested). Audit events `complaint.approved` hold a hash only, never complaint text.
- Phase 5: migration `0001` named the status constraint `ck_complaints_ck_complaints_status_valid` (the naming
  convention prefixed an already-prefixed name). `0005` drops it by that exact name with `op.f()` and recreates
  it as `ck_complaints_status_valid`; downgrade restores the old name so the schema matches `0004` exactly.
  Use short names, or `op.f()` for exact ones, in later migrations.
- Phase 6: the plan file was a stub, so the scope follows the roadmap line (verified recipient, submission
  adapter, email, acknowledgements; milestone: traceable and idempotent) and the project rules.
- Phase 6: recipients are never guessed. A recipient exists only if a person added it to the recipients
  file (`backend/app/data/recipients.json`, or `RECIPIENTS_FILE`) with: `id`, `discom`, `categories`
  (`["*"]` or a list), `name`, `email`, `official_source_url` (https, the official page it was checked
  against), `verified_on` (ISO date), `verified_by`, `active: true`. An incomplete or malformed entry is
  ignored (and logged), never repaired. The packaged file is empty, so nothing can be sent until a person
  has checked a real address. An exact-category recipient beats a `*` one; a tie is refused, not guessed.
  `test_only: true` entries (no source needed) work only with `APP_ENV=development`.
- Phase 6: the citizen confirms the exact complaint AND recipient. `GET .../submission-preview` returns a
  `send_hash` over the approved content hash, the recipient and the attachment manifest.
  `POST .../submissions` needs that hash and `confirm: true`. If the recipient file or anything else
  changed since the citizen looked, it answers 409 and sends nothing.
- Phase 6: everything is checked again at send time: still `approved`, the evidence rule (as Phase 5
  planned), and that the content still matches the hash the citizen approved. Approval alone is not enough.
- Phase 6: idempotent and duplicate-proof. A required `Idempotency-Key` header. A `pending` row is
  committed BEFORE sending. A partial unique index allows one live (`pending` or `sent`) submission per
  complaint. The same key returns the stored result and never sends again; a failed attempt can only be
  retried with a new key. If the server stops between the provider accepting the email and our database
  update, the row stays `pending` and blocks a second send. That is the safe direction (no duplicate), but
  it needs a manual check with the provider. A reconcile step is not built.
- Phase 6: `sent` means the email provider accepted the message. It is never shown as the authority having
  received, registered or accepted the complaint. Acknowledgement is a separate `submission_events` row.
  Today only the citizen can report it (`citizen_reported`) and it is shown as the citizen's report.
  `delivered` is not an acknowledgement; `bounced` sets `delivery_problem`.
- Phase 6: no public provider-callback endpoint yet. `record_provider_event()` exists and is tested, but a
  callback endpoint needs the chosen provider's signature check first, so it is left out rather than
  built unauthenticated. Inbound replies are not read either.
- Phase 6: email adapter like the other adapters. `ConsoleEmailSender` is development only (keeps the
  message in memory, logs the header). `SmtpEmailSender` uses the standard library (STARTTLS, login) and
  works with any SMTP relay; it is tested with a mocked SMTP only, never a live server. Fail closed (503)
  otherwise. Errors become a short code (`smtp_error`, `unexpected_error`); provider details are never
  stored or shown.
- Phase 6: the email says who JanAwaz is (an independent platform, not part of any government body or
  electricity company, in English and Hindi) and that the consumer wrote and approved the complaint. It
  carries a case reference `JA-<12 hex>` in the subject and body, and `Reply-To` is `EMAIL_REPLY_TO`. The
  wording is a first draft: have it read by someone who knows how DISCOM offices write and read.
- Phase 6: attachments. Only documents (bills, photos of documents) are attached, up to 15 MB in total
  (`EMAIL_MAX_ATTACHMENT_BYTES`). Videos and audio are too large for email: they are listed with their
  SHA-256 and "not attached". The authority therefore cannot see the video yet. Sharing it needs a
  short-lived signed link or an agreed channel, which is a decision for later.
- Phase 6: the citizen's phone or email is NOT put in the email. The complaint text may contain it if the
  citizen wrote it. Whether the authority needs a contact route, and the consent for sharing one, is an
  open product question.
- Phase 6: limit of 5 submission attempts per user per hour (assumption, counted from
  `submission.attempted` audit rows, failed attempts included). Audit events hold ids, the reference, the
  provider and short codes only, never the complaint text or the acknowledgement note.
- Phase 6: `submitted` is final. Reopen only works from `approved`, edits and uploads need `draft`, so a
  sent complaint cannot be changed or taken back. A database check requires approval proof for any status
  other than `draft`. The old `approved_has_proof` check was replaced by `nondraft_has_proof` in `0006`.
- Phase 7: the plan file is a stub, so scope follows the roadmap line (verified rules, reminders,
  escalation, security review, supervised pilot) and the project rules. Built in slices; slice 7.1 is
  the verified rules file only.
- Phase 7: deadlines and escalation levels are never guessed. A rule exists only if a person added it to
  the rules file (`backend/app/data/rules.json`, or `RULES_FILE`) with: `id`, `discom`, `categories`
  (`["*"]` or a list), `level` (whole number 1-5; 1 = first authority), `authority_name`, `response_days`
  (whole number of calendar days, 1-365), optional `recipient_id` (an id in the recipients file; checked
  when escalation is built, not here), `official_source_url` (https), `verified_on` (ISO date),
  `verified_by`, `active: true`. An incomplete or malformed entry is ignored (and logged), never
  repaired. Booleans and strings are not accepted as numbers. The packaged file is empty.
  An exact-category rule beats a `*` one; a tie is refused, not guessed. `test_only: true` entries (no
  source needed) work only with `APP_ENV=development`.
- Phase 7: `escalation_chain()` returns levels 1, 2, 3 in order and stops at the first level with no
  single verified rule. A level is never skipped. With no rule for level 1 there is no chain, so later
  slices do nothing for that complaint (no reminder, no escalation).
- Phase 7: days are calendar days, counted from when a level's clock starts (`Rule.due_at`). Which event
  starts the clock (for level 1, the `sent_at` of the live submission) is decided in the reminders slice.
- Phase 7.2: a reminder is a notice to the citizen only. It never contacts an authority and starts no
  escalation. Notify-only was chosen so that anything that reaches an authority still goes through the
  Phase 6 preview, approval and idempotent send (slice 7.3).
- Phase 7.2: a complaint is reminded when it is `submitted`, its live submission is `sent`, exactly one
  verified level-1 rule covers its DISCOM and category, and `sent_at` plus the rule's calendar days has
  passed (due exactly at the deadline counts). The clock starts at `sent_at` (the provider accepted the
  message), not at approval. No rule, no `sent_at`, no connection or no category means no reminder.
- Phase 7.2: a citizen-recorded `official_reply` stops the reminder; `official_acknowledged` does not,
  because an acknowledgement is not a response. Both are the citizen's own report.
- Phase 7.2: one reminder per complaint per level, enforced by the database (`uq_reminders_complaint_level`).
  The row is committed BEFORE any email is tried, so a crash or a second job run cannot remind twice. If
  two runs race, the second gets the unique violation and counts it as already reminded. Only level 1 is
  reminded until escalation exists.
- Phase 7.2: the reminder copies the rule it used (rule id, authority name, days, source URL, verified
  date, due date), so a later change to the rules file cannot rewrite what the citizen was told.
- Phase 7.2: the row is the in-app notice. The email copy goes only to the citizen's own VERIFIED email,
  once. `email_status` is `sent`, `failed`, `skipped` (`no_verified_email` or `email_unavailable`) or
  `pending`. A failed email is not retried automatically (the notice still exists); a reminder left
  `pending` by a crash needs a manual look, like a `pending` submission. A citizen with only a mobile
  number gets the in-app notice only, because there is no real SMS provider yet.
- Phase 7.2: the email carries the case reference, the authority, the days, the rule's official source
  and date, and says JanAwaz has contacted no one. It does not carry the complaint title or text. Audit
  events (`reminder.created`, `reminder.email_sent|failed|skipped`) hold ids, level, rule id and a short
  error code only. The job prints counts only.
- Phase 7.2: there is no scheduler yet. `python -m app.jobs.send_reminders [--dry-run]` is run by hand or
  from cron; a scheduler belongs with the pilot slice. Without a working email sender the in-app
  reminders are still created.
- Phase 7.3: escalation is a request by the citizen, never automatic. The citizen asks for a draft
  (`POST /complaints/{id}/escalations`), reviews the facts, approves, previews and confirms the send. The
  first complaint's rules all apply again: approval bound to a hash, previewed `send_hash`, a `pending` row
  committed before sending, an `Idempotency-Key`, one live submission per complaint AND level (database rule).
- Phase 7.3: when an escalation is allowed. The complaint was sent (`sent`), the verified chain reaches the
  level that was sent AND the next one (`escalation_chain`, a level is never skipped), the sent level's
  `response_days` counted from that submission's `sent_at` have passed (exactly at the deadline counts), the
  citizen has not recorded an `official_reply` on that submission, and the next level's rule names a
  verified recipient. Otherwise it is refused with a reason (`not_submitted`, `no_verified_rule`,
  `no_next_authority`, `not_due`, `reply_recorded`, `no_verified_recipient`). It is checked again at
  approval and at send time, so a reply recorded after the draft still stops it.
- Phase 7.3: a recorded reply blocks escalation, because the message says no reply was received.
  `official_acknowledged` does not block (an acknowledgement is not a response), as in 7.2. A citizen who is
  unhappy with a reply has no path yet: that is a different statement and needs its own wording and review.
  A delivery bounce does not block; it is shown as `delivery_problem`.
- Phase 7.3: the escalation message states that "the consumer states that no reply has been received". The
  approval therefore needs an explicit `no_reply_confirmed: true` from the citizen, next to `confirm: true`.
  JanAwaz cannot know whether an authority replied by some other channel, and does not claim to.
- Phase 7.3: the facts of the message are computed from the verified rules at review time and covered by
  `review_hash`; `approved_facts` keeps a copy of exactly what was approved. A rules-file change between
  review, approval and send makes the hash stale (409) rather than silently changing the message. The sent
  history shows the approved copy, never today's rules.
- Phase 7.3: the next office is the `recipient_id` named by the next level's rule. The recipients file gains
  an optional `level` (default 1, 1-5). A rule's recipient must exist, be of the same DISCOM, cover the
  category and have exactly that level, or there is no escalation (503 at send time). The first-complaint
  lookup (`resolve_recipient`) only considers level 1, so adding a level-2 office to the file cannot make
  the first submission ambiguous.
- Phase 7.3: the escalation email carries a new case reference and the earlier one, the previous authority,
  its response days with the official source and date checked, the due date, the citizen's optional note
  (up to 1000 characters, their own words), the full complaint and the same evidence manifest and document
  attachments. Videos are still not attached. It does not carry the citizen's phone or email. Audit events
  hold ids, level and hashes only, never the note or the complaint text.
- Phase 7.3: the complaint stays `submitted`; the escalation row has its own `draft` / `approved` /
  `submitted` status. The citizen's later acknowledgement or reply report attaches to the latest level that
  was sent. Reminders still cover level 1 only and ignore level 2+ submissions (so an escalation cannot
  restart or duplicate the level-1 clock).
- Phase 7.3: the downgrade of migration `0008` deletes escalations and the submissions (and events) made
  from them: they cannot exist without the new columns.
- Phase 7.4: there is one `Settings` class (`app/core/config.py`). Anything other than `APP_ENV=development`
  is treated as production, so a typo fails safe. In that mode the server refuses to start with the default
  secret, console or fake adapters, wildcard or non-https CORS, or the example database password.
- Phase 7.4: the per-address login limit is in memory and per process on purpose: it is a first defence against
  floods, and adds no table. The exact limits (per contact, per user) stay in the database. `X-Forwarded-For` is
  believed only with `TRUST_PROXY_HEADERS=true`, and then only its last entry.
- Phase 7.4: the AI instructions accept only a plain language code; the citizen's text goes between
  `<complaint>` tags that the text cannot close. This reduces prompt injection; it does not remove it, which is
  why the AI never saves or sends anything and the citizen approves the exact text.
- Phase 7.4: caps against abuse are 50 open drafts and 2 GB of evidence per person and a 210 MB request body.
  They are settings (`MAX_DRAFTS_PER_USER`, `MAX_MEDIA_BYTES_PER_USER`, `MAX_REQUEST_BODY_BYTES`).
- Frontend slice 1: text lives in one file in two languages, with a test that both have the same keys and
  `{values}`. The Hindi is a first draft pending a native-speaker review. The login token is kept in
  `localStorage` (see `docs/phases/frontend.md` for the trade-off and when to revisit it).
- Frontend slice 1: an AI suggestion only fills the form on screen. The citizen presses Save, which is the
  normal `PATCH`. The screen says that an AI wrote it and that the text is sent to an AI service.
