# API Contract

- GET /health -> 200 {"status": "ok"}
- POST /connections/validate
  - body: {"discom": "SBPDCL" | "NBPDCL", "ca_number": "<text>"}
  - 200 {"discom": "...", "ca_number_normalized": "..."}
  - 422 for an unknown DISCOM or an invalid CA Number
  - Stateless: stores nothing and does not reveal whether the connection exists.

## Authentication

Login is by one-time code. Send the returned token as `Authorization: Bearer <token>` on every
endpoint below that needs a user. Missing, malformed, unknown, expired or revoked tokens are
`401` with `WWW-Authenticate: Bearer`.

- POST /auth/otp/request  body {"kind": "email" | "mobile", "value": "<text>"}
  - 202 {expires_in_seconds, resend_after_seconds} (same answer whether or not an account exists)
  - 422 not a valid email or mobile; 429 too many requests (`Retry-After` seconds);
    503 login not available (not configured, or the code could not be delivered)
- POST /auth/otp/verify  body {kind, value, code}
  - 200 {access_token, token_type: "bearer", expires_at, user_id}; creates the account on first login
  - 400 {"detail": "Invalid or expired code"} for every kind of failure
- POST /auth/logout -> 204 (revokes this token)
- GET /auth/me -> 200 {id, preferred_language, contacts: [{kind, masked}]}

Mobile numbers: `98765 43210`, `+91 98765-43210` and `09876543210` all become `+919876543210`.

## Connections (needs login)

- POST /connections  body as /connections/validate -> 200 {id, discom, ca_number_normalized}.
  Links the connection to you; repeating it is harmless. 422 for an invalid CA Number.
- GET /connections -> 200 [connection, ...] (only ones you linked)
- GET /connections/{id}/complaints -> 200 [complaint, ...] (only your own); 404 if you have not linked it

## Complaints (needs login)

- POST /complaints  body {connection_id?, category?, title?, description?} -> 201 complaint (a draft).
  404 if `connection_id` is not one you linked.
- GET /complaints -> 200 [complaint, ...] (yours, newest first)
- GET /complaints/{id} -> 200 complaint; 404 if missing or not yours
- complaint = {id, connection_id, status, category, title, description, created_at, approved_at}
  (`status` is `draft`, `approved` or `submitted`; `approved_at` is null for drafts)

- PATCH /complaints/{id}  body: any of {category, title, description}; only the fields sent change
  (send null to clear). category is one of: no_power, voltage_fluctuation, billing, meter, transformer,
  line_damage, new_connection, safety_hazard, other.
  - 200 complaint; 404 missing or not yours; 409 not a draft; 422 invalid value

## Approval (needs login)

A complaint is never approved by anything but the citizen's own request. Another user's complaint is `404`.

- GET /complaints/{id}/review -> 200 {complaint, connection: {discom, ca_number} | null,
  media: [{id, kind, content_type, size_bytes}], evidence: {...as GET .../evidence}, ready, missing: [..],
  review_hash}
  - `missing` can contain `connection`, `category`, `title`, `description`, `evidence`.
  - Read-only, works for drafts and approved complaints. The `review_hash` changes whenever the text,
    category, connection, attached files or assisted-alternative reason change.
- POST /complaints/{id}/approve  body {"review_hash": "<64 chars from review>", "confirm": true}
  - 200 complaint with `status: approved` and `approved_at`. The complaint is now locked.
  - 404 not yours; 409 not a draft, or changed since the review (review again); 422 not ready
    (`detail` = {message, missing: [..]}), or `confirm` is not true, or the hash is malformed
- POST /complaints/{id}/reopen -> 200 complaint back to `draft` (approval cleared, must be given again);
  404 not yours; 409 not approved

Once approved: PATCH, media upload and delete, and evidence-exception requests all answer 409.

## AI drafting (needs login)

- POST /complaints/{id}/ai/draft  body {"text": "<1-5000 chars>", "language": "<optional code, e.g. hi>"}
  - 200 {"suggestion": {title, category, description, missing_details: [..]}, "ai_generated": true}
  - Saves nothing. To accept it, the citizen sends the (edited) fields with `PATCH /complaints/{id}`.
  - 404 not your complaint; 413 text over 5000 chars; 422 empty text; 429 hourly limit (`Retry-After`);
    502 AI failed (details never shown); 503 AI not configured

## Voice to text (needs login)

- POST /media/{media_id}/ai/transcribe  optional body {"language": "<code>"} (default `hi`)
  - 200 {"text": "...", "language": "hi", "truncated": false, "ai_generated": true}
  - Saves nothing. Use the text as input to `POST /complaints/{id}/ai/draft`, after the citizen has read it.
  - 404 not your file; 422 the file is not audio, or no speech was recognized; 429 hourly limit
    (`Retry-After`); 502 transcription failed (details never shown); 503 not configured

## Evidence media (Phase 3)

All endpoints need a logged-in user (see Authentication). Another user's complaint or file is always
`404`, never `403`, so existence is not revealed. Evidence can only change while the complaint is a draft.

- POST /complaints/{id}/media (multipart form: `kind` = video|audio|document, `file`,
  `client_captured_at` required for video, ISO 8601)
  - 201 {id, complaint_id, kind, content_type, size_bytes, created_at}
  - 404 not your complaint; 409 complaint not a draft, per-kind limit reached, or video already
    used as evidence; 413 too large; 415 file's real type not allowed for this kind;
    422 empty file, bad or missing capture time, unknown kind
- GET /complaints/{id}/media -> 200 [media, ...]
- GET /media/{id}/content -> the file, as an attachment with `X-Content-Type-Options: nosniff`
- DELETE /media/{id} -> 204 (draft complaints only)
- POST /complaints/{id}/evidence-exception  body {"reason": "<10-1000 chars>"}
  - 201 {id, complaint_id, status: "pending_review"}
  - 409 if a request already exists or the complaint already has a video
- GET /complaints/{id}/evidence -> 200 {video_count, audio_count, document_count,
  assisted_alternative_status, evidence_requirement_met}
  - `evidence_requirement_met` is true with at least one video, or an approved assisted alternative.

Accepted formats (checked from the file's bytes): video mp4, mov, webm; audio webm, ogg, mp3, wav, m4a;
document pdf, jpeg, png. Default limits: video 200 MB (3 per complaint), audio 25 MB (5), document 15 MB (10).

## Submission (Phase 6, needs login)

Only an `approved` complaint can be sent, only to a verified official recipient, and only after the
citizen confirms the exact complaint, recipient and attachments. Another user's complaint is `404`.

- GET /complaints/{id}/submission-preview -> 200 {complaint_status, recipient: {id, name, email,
  official_source_url, verified_on} | null, attachments: [{kind, content_type, size_bytes, sha256,
  attached}], can_submit, blockers: [..], send_hash}
  - `blockers` can contain `not_approved`, `already_submitted`, `submission_in_progress`,
    `approval_outdated`, `no_verified_recipient`, and the approval items (`connection`, `category`,
    `title`, `description`, `evidence`). `send_hash` is null when there is no recipient.
  - Only documents are attached to the email (up to 15 MB in total). Videos and audio are listed with
    their SHA-256 but not attached.
- POST /complaints/{id}/submissions  header `Idempotency-Key: <8-128 chars: letters, digits . _ : ->`
  body {"send_hash": "<64 chars from the preview>", "confirm": true}
  - 201 submission {id, complaint_id, status, reference, recipient_name, recipient_email,
    recipient_source_url, recipient_verified_on, attachments, sent_at, error_code, created_at,
    acknowledged, delivery_problem, events}. The complaint becomes `submitted` and is locked for good.
  - The same key again: 200 with the stored result and nothing is sent again. If that attempt had
    failed: 409 (use a new key to retry). If it is still pending: 409.
  - 404 not your complaint; 409 not approved, already submitted, approval no longer matches, recipient or
    content changed since the preview (`send_hash` is stale), or another submission is in progress;
    422 missing/invalid key, key reused for a different confirmation, `confirm` not true, or the
    complaint is no longer ready (`{message, missing}`); 429 hourly limit (`Retry-After`);
    502 the provider did not accept it (`{message, submission_id}`, details never shown);
    503 no verified recipient for this DISCOM and category, or email is not configured
- GET /complaints/{id}/submissions -> 200 [submission, ...] every attempt, oldest first, with events
  - `status: sent` means the provider accepted it. `acknowledged` is true only when an
    `official_acknowledged` event exists. `delivery_problem` is true after a bounce.
- POST /complaints/{id}/acknowledgements  body {"kind": "official_acknowledged" | "official_reply",
  "official_reference": "<optional, 100 chars>", "note": "<optional, 1000 chars>"}
  - 201 event {id, kind, source: "citizen_reported", official_reference, note, created_at}
  - 409 nothing has been sent yet; 422 any other kind. This is the citizen's own report, shown as such.
  - Provider events (`delivered`, `bounced`) have no public endpoint yet: a provider callback needs
    signature checking first.

## Reminders (Phase 7.2)
A reminder is a notice to the citizen that a verified response time has passed. It is only a notice:
nothing was sent to the authority. Reminders are created by `python -m app.jobs.send_reminders`, not by
an endpoint.
- GET /reminders -> 200 [reminder, ...] the user's own reminders, newest first
- GET /complaints/{id}/reminders -> 200 [reminder, ...]; 404 not your complaint
  - reminder: {id, complaint_id, reference, level, authority_name, response_days, due_at,
    rule_source_url, rule_verified_on, email_status, created_at}
  - `email_status` is about the optional email copy to the citizen: `sent`, `failed`, `skipped` or
    `pending`. The notice exists either way. The response never holds the complaint text or any address.
