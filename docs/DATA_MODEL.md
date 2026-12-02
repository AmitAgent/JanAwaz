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
`status` (`draft` or `approved`), `category`, `title`, `description`. A complaint may only use a connection
its user has linked. Phase 5 (migration `0005`) adds `approved_at` and `approved_hash`: when the citizen
approved, and the hash of exactly what they reviewed. A database check requires both whenever
`status = 'approved'`. `submitted` will be added by Phase 6.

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
file size only). Metadata holds ids, kind, type and
size only: never filenames, hashes, reasons, file contents, phone numbers, emails or codes.
