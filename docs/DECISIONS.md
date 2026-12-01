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
