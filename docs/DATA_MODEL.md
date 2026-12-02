# Data Model

All primary keys are internal UUIDs. All tables except `audit_events` have `created_at` / `updated_at`.

## users
Citizen account (identity only). `preferred_language`, `is_active`.

## contact_methods
Email or mobile of a user. Unique on (`kind`, `value`); `kind` is `email` or `mobile`.

## connections (Phase 2)
An electricity connection. `discom` (`SBPDCL` or `NBPDCL`) + `ca_number_normalized`, unique together.
Only the normalized CA Number is stored. CA Numbers never go into audit events.

## user_connections (Phase 2)
Link between a user and a connection they claimed. Unique on (`user_id`, `connection_id`).
Many users can link the same connection. A link never exposes other users' complaints.

## complaints
Citizen complaint. `user_id` (required), `connection_id` (optional, Phase 2),
`status` (`draft`, `approved` or `submitted`), `category`, `title`, `description`. A complaint may only use a connection
its user has linked. Phase 5 (migration `0005`) adds `approved_at` and `approved_hash`: when the citizen
approved, and the hash of exactly what they reviewed. A database check requires both whenever
`status` is not `draft`. Phase 6 (migration `0006`) adds `submitted`: the approved complaint was handed to
the email provider. It stays locked and cannot be reopened.

## media_assets (Phase 3)
A file attached to a draft complaint: `kind` is `video`, `audio` or `document`. Metadata only
(`content_type`, `size_bytes`, `sha256`, `storage_key`); the bytes live in storage. `content_type`
is sniffed from the file, never taken from the client. The original filename is not stored.
`client_captured_at` is the recording time the client claims for a video. A partial unique index
on `sha256` where `kind = 'video'` means one video file can be evidence for only one complaint.

## evidence_exceptions (Phase 3)
The assisted alternative for citizens who cannot record a fresh video. One per complaint
(`complaint_id` unique). `reason`, `status` (`pending_review`, `approved`, `rejected`).
Only the request exists so far; reviewer actions come in a later phase.

## submissions (Phase 6)
One attempt to send an approved complaint to an official recipient. `status` is `pending` (written and
committed before anything is sent), `sent` (the email provider accepted it) or `failed`. `sent` does NOT
mean the authority received or registered the complaint. Stores exactly what was sent: `approved_hash`
(what the citizen approved), `send_hash` (what they confirmed: content, recipient and attachments),
the recipient copied from the recipients file (`recipient_id`, `recipient_name`, `recipient_email`,
`recipient_source_url`, `recipient_verified_on`), `attachment_manifest` (kind, type, size, SHA-256 and
whether it was attached), `reference` (the case reference `JA-...` placed in the subject and body),
`provider`, `provider_message_id`, `error_code` (a short code, never provider details) and `sent_at`.
Rules in the database: `(complaint_id, idempotency_key)` is unique, `sent` needs `sent_at`, and a partial
unique index allows at most one `pending` or `sent` row per complaint AND level (any number of `failed`
ones). Since 7.3: `level` (1 = the first complaint, 2 and up = an escalation) and `escalation_id` (set exactly
when `level` > 1, enforced by `ck_submissions_escalation_matches_level`).

## submission_events (Phase 6)
Append-only facts after sending. `kind`: `delivered`, `bounced`, `official_acknowledged`,
`official_reply`. `source`: `provider`, `citizen_reported`, `reviewer`. Only `official_acknowledged`
means the authority acknowledged; today only the citizen can report that, and it is stored as
`citizen_reported`, never as verified. `official_reference` is the authority's own number if the citizen
gives it.

## reminders (Phase 7.2)
A notice to the citizen that a verified response time has passed. `complaint_id`, `user_id`,
`submission_id`, `level` (1 for now), and a copy of the rule used: `rule_id`, `authority_name`,
`response_days`, `due_at`, `rule_source_url`, `rule_verified_on`. `email_status` (`pending`, `sent`,
`failed`, `skipped`), `error_code` (short code only) and `provider_message_id` describe the optional email
copy. One reminder per complaint and level (`uq_reminders_complaint_level`), so nobody is reminded twice.
Never sent to an authority.

## escalations (Phase 7.3)
A citizen's request to take a complaint to the next verified authority. `complaint_id`, `user_id`, `level`
(2 to 5), `from_submission_id` (the sent submission one level down), `note` (the citizen's own text, editable
while a draft), `status` (`draft`, `approved`, `submitted`). Approval proof: `approved_at`, `approved_hash`
(over the facts, the note and the complaint's approved hash) and `approved_facts` (a copy of exactly what
was approved, so a later rules change cannot rewrite history). A database check requires all three for any
status other than `draft`. One escalation per complaint and level (`uq_escalations_complaint_level`). The
message that goes out is a `submissions` row with `level` = this level and `escalation_id` = this row.

## otp_challenges (Authentication)
One login code sent to a contact. `kind`, `contact_hash` and `code_hash` (both HMAC-SHA256, so no phone
numbers, emails or usable codes are stored), `expires_at`, `attempts`, `consumed_at`. A challenge dies when
used, replaced by a newer one, expired, or out of attempts.

## auth_sessions (Authentication)
A login. `user_id`, `token_hash` (SHA-256 of the bearer token; unique), `expires_at`, `revoked_at`.
Deleted with the user.

## audit_events
Append-only log: `actor_user_id`, `action`, `entity_type`, `entity_id`, `event_metadata`.
Actions so far: `complaint.draft_created`, `connection.created`, `connection.linked`,
`media.uploaded`, `media.deleted`, `evidence_exception.requested`, `auth.otp_requested`,
`auth.login`, `auth.logout`, `ai.draft_requested` (provider and text length only),
`complaint.draft_updated` (names of the changed fields only), `ai.transcribe_requested` (provider and
file size only), `complaint.approved` (hash only), `complaint.reopened`, `submission.attempted`,
`submission.sent`, `submission.failed` (short error code only), `submission.event_recorded` (kind and
source only), `reminder.created` (ids, level and rule id only), `reminder.email_sent`,
`reminder.email_failed`, `reminder.email_skipped` (short error code only). Metadata holds ids, kind, type and
size only: never filenames, hashes, reasons, file contents, phone numbers, emails or codes.
