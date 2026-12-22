# Frontend (Next.js)

The citizen's screens, built in slices. Each slice is its own pull request. The backend is the source of
truth: the frontend never decides who may see, approve or send a complaint.

## Slices

| Slice | Screens | Status |
|---|---|---|
| 1 | Foundation (API client, Hindi/English, login state), login by one-time code, dashboard with connections, new complaint, complaint editor with the AI draft helper | Done |
| 2 | Evidence: upload video, audio and documents; fresh-video capture time; assisted-alternative request; voice to text | Next |
| 3 | Review, approve (with the `review_hash`), reopen | |
| 4 | Submission preview, send (idempotency key), acknowledgement report | |
| 5 | Reminders, escalation (needs verified rules), timeline | |

## Structure

```
frontend/
  app/            pages (App Router): /, /login, /dashboard, /complaints/new, /complaints/[id]
  components/     Providers, Shell (header, language switch), Message (error/status lines)
  lib/api.ts      the only code that calls the backend; typed endpoints; ApiError
  lib/messages.ts every sentence the citizen sees, English and Hindi
  lib/i18n.tsx    language choice, t(), and error-to-sentence mapping
  lib/auth.tsx    login state, redirect when the server says 401
```

## Rules this slice follows

- All text lives in `lib/messages.ts`. A test fails if English and Hindi differ in keys or `{values}`.
- Errors are shown as a sentence in the citizen's language, never as raw server text.
- Pages that need a login redirect to `/login`; a 401 from any call clears the login and does the same.
- An AI suggestion only fills the form. Nothing is saved until the citizen presses Save, which is the
  `PATCH` the backend already requires. The screen says an AI wrote it and that text is sent to an AI service.
- Forms use real labels, large touch targets, visible focus, `role="alert"` for errors, and no colour-only meaning.
- No `dangerouslySetInnerHTML` anywhere (the login token is in `localStorage`, so XSS must stay impossible).

## Decisions

- The login token is kept in `localStorage` so a citizen is not logged out whenever the tab closes. The
  trade-off is that script injected into a page could read it. Mitigations: React escapes all text, nothing
  renders HTML, and the backend sets a strict content policy on its own responses. Moving to an `HttpOnly`
  cookie would need CSRF protection and backend changes; revisit before the pilot.
- The language is chosen from the saved choice, else the browser language (Hindi if it starts with `hi`),
  and can be switched at any time from the header.
- The Next.js server sends `nosniff`, `X-Frame-Options: DENY`, `no-referrer`, and a permissions policy that
  allows the camera and microphone for this site only (needed in slice 2). A full content-security policy is
  not set yet: Next.js needs a nonce setup for that, planned with slice 2.

## Slice 2, PR 3: voice to text

- `components/VoiceInput.tsx`, under the first box on the draft page: "Speak instead of typing". The citizen
  accepts a short notice first (the voice goes to a speech service, the recording is deleted afterwards, the
  text may have mistakes), then records up to 2 minutes (`MAX_VOICE_SECONDS`) with a countdown. Under 2
  seconds counts as a mistake.
- Flow: record (audio only, 32 kbps) -> `POST /complaints/{id}/media` kind `audio` ->
  `POST /media/{id}/ai/transcribe` with the page language -> text is added on a new line to the first box
  (never over the 5000 limit) -> the audio file is deleted again (`DELETE /media/{id}`, best effort).
  The citizen reads and fixes the text; nothing is saved until they use "Help me write it" and Save.
- Errors in plain words: no words heard (422), transcription failed so type instead (502), recording limit
  (409), too many requests (429, existing message). If the browser has no microphone support or the page is
  not https, the control is simply not shown, because typing still works.
- Closes the "no consent text for voice use" part of the security review for the citizen's side. A lawyer
  should still check the wording.
- Development uses the fake speech provider, so the text is a placeholder such as
  `[fake transcript of N bytes of audio/webm]`. Real speech needs `SPEECH_*` settings and a live test,
  including Hindi and Bhojpuri or Maithili speakers (the speech service may not support them well).
- Checked: lint, type check, 42 unit tests, production build. NOT checked: recording in a real browser,
  or a real speech service.

## Slice 2, PR 2b: assisted alternative (citizen side)

- `components/AssistedRequest.tsx`, in the evidence section while the complaint has no video. A link "I cannot
  record a video" opens a short form: four ready reasons (dark home, cannot speak, afraid to show face,
  phone cannot record) or the citizen's own words (10 to 1000 characters), sent to
  `POST /complaints/{id}/evidence-exception`.
- It then shows the status: waiting, accepted or not accepted. The text promises no time and says the
  complaint cannot be approved until a person has read the request, and that recording a video is still possible.
- NOT built: the reviewer action. Nobody can approve or reject a request yet, so every request stays
  "waiting". This must exist before the pilot. A citizen cannot withdraw a request (no endpoint).
- Reasons are stored in the language the citizen used.

## Slice 2, PR 2: live video recording

- `components/VideoRecorder.tsx`, shown in the evidence section while a complaint has fewer than 3 videos.
  There is no file picker: the video is recorded with the camera and microphone (`MediaRecorder`).
- Before the camera opens the citizen must accept a notice: the video is stored as proof, software may
  process it, and it cannot be deleted after upload. Hindi and English.
- At most 5 minutes (`MAX_VIDEO_SECONDS`): a countdown shows and the recording stops by itself. Bitrate is
  1 Mbps video and 64 kbps audio, so 5 minutes is about 40 MB, under the backend's new 60 MB cap.
- Face: an oval frame over the live picture and a once-a-second check. A second counts as "face visible"
  when the picture is bright enough, is not a flat single-colour picture (a covered lens), and, where the
  browser has `FaceDetector`, shows a face. A warning shows when a check fails.
- Quality gate (owner decision, replaces the earlier "warning only"): a recording is refused unless the face
  was visible at least 15 seconds in total (`MIN_FACE_SECONDS`) and speech was heard at least 10 seconds in
  total (`MIN_VOICE_SECONDS`, measured with an `AnalyserNode`). The citizen sees how many seconds were
  counted and must record again. Seconds are counted only between Start and Stop. If the browser cannot
  measure sound, voice is not held against the citizen.
- Limits of the gate: it runs in the browser, so a skilled person can bypass it, and without `FaceDetector`
  (most desktop Chrome) it cannot tell a face from another bright, busy picture. A real face model or a
  server check (Phase 4 video understanding) is still needed. People who cannot meet the gate (dark home,
  veil, no voice) use the assisted alternative (PR 2b).
- After recording the citizen watches the video, then records again or uploads. Upload shows progress
  (`XMLHttpRequest`, since `fetch` cannot) and a retry button that keeps the recording.
- `capture time` sent to the server is when recording started (`client_captured_at`).
- Backend: `DELETE /media/{id}` on a video now answers 403 (`VideoCannotBeDeleted`), even in a draft.
  Documents and audio can still be removed from a draft. `max_video_bytes` is now 60 MB.
- The camera needs https. It works on `localhost`; on a phone over Wi-Fi it needs an https tunnel.
- Not built: server check of face or spoken sentence (Phase 4 video understanding), and how the authority sees the video. Retention period and the consent wording
  need a lawyer's review (see `docs/SECURITY_REVIEW.md`).
- Checked: lint, type check, 32 unit tests, production build, 449 backend tests. NOT checked: recording in
  a real browser or on a phone.

## Slice 2, PR 1: evidence section and documents

- `components/Evidence.tsx` on the draft page: shows whether the evidence rule is met, lists documents,
  adds (PDF, JPG, PNG, up to 15 MB, 10 per complaint) and removes them. Only drafts show it.
- The backend has no "photo" kind. Photos are uploaded as `document` (JPEG or PNG) and are meant for bills
  and papers. The required evidence is a video (or an approved assisted alternative).
- Decisions from the owner (built in PR 2, see below): the video is proof for JanAwaz, recorded live
  in the app (no file picker), at most 5 minutes, and the citizen cannot delete it. Face should be visible:
  frame, light check and a warning, not a hard block. Videos are too big for email, so how the authority
  sees the video is still open.
- Limits in `lib/api.ts` (`MAX_DOCUMENT_MB`, `MAX_DOCUMENTS`) copy the backend settings. If the backend
  changes, change them too.
- Checked: lint, type check, 26 unit tests, production build. NOT checked: a live upload against the real
  backend and the page in a browser (no PostgreSQL in the build sandbox).

## Slice 5: replies, reminders, escalation

- `components/Reminders.tsx` (dashboard and sent complaint) and `components/Escalation.tsx` (sent complaint):
  record a reply or acknowledgement, then draft, note, approve, preview and send an escalation.
- Not built: a combined timeline. The sending history remains the record.
- Checked: lint, type check, unit tests, production build. NOT checked: a browser, or a live run against the backend.

## Face check

- `lib/face.ts` detects faces in the browser with `@vladmandic/face-api` (model in `public/models`); this replaces the
  optional built-in `FaceDetector`. Face warnings are read aloud. Not yet checked on a real phone.

## Not done, and not verified

- **Hindi has not been read by a native speaker.** It is a careful first draft. Someone from Bihar should
  review every line in `lib/messages.ts` before any real citizen sees it.
- **The pages have not been looked at in a browser or on a phone.** Checks so far: lint, type check, unit
  tests, a production build, pages answering 200 with the right headers, and the real backend flow driven
  through `lib/api.ts` (login, wrong and right code, connection, draft, AI suggestion, save, logout).
  Layout, focus order and screen-reader behaviour still need a person with a real device and a screen reader.
- No browser-level (end to end) tests yet.
- Rendering of the components is not unit tested (no component test setup yet).
- `npm audit` still reports 2 issues in the PostCSS inside Next.js 15 (fix needs Next.js 16); see item J2 in `docs/SECURITY_REVIEW.md`.

## Run it

```
cd backend && uvicorn app.main:app --reload      # APP_ENV=development prints login codes in this log
cd frontend && npm install && npm run dev        # http://localhost:3000
cd frontend && npm run lint && npm run typecheck && npm test && npm run build
```

Set `NEXT_PUBLIC_API_URL` if the backend is not at `http://localhost:8000`, and add the frontend's address
to the backend's `CORS_ORIGINS`.
