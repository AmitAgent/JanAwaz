# API Contract

- GET /health -> 200 {"status": "ok"}
- POST /connections/validate
  - body: {"discom": "SBPDCL" | "NBPDCL", "ca_number": "<text>"}
  - 200 {"discom": "...", "ca_number_normalized": "..."}
  - 422 for an unknown DISCOM or an invalid CA Number
  - Stateless: stores nothing and does not reveal whether the connection exists.

## Evidence media (Phase 3)

All endpoints need an authenticated user. Until login/OTP exists they answer
`401 {"detail": "Authentication is not available yet"}`. Another user's complaint or file is always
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

Endpoints that link a connection or list a user's connections and complaints need
authenticated users. They are added once login/OTP exists, not before.
