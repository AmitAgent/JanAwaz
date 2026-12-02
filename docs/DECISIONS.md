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
