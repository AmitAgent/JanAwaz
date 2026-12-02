# Phase 4 - AI

The original plan text is not in the repo, so this file records what is being built. Correct it if the
plan says otherwise.

Principle (from PROJECT_CONTEXT): AI outputs are suggestions, never authorization. The AI never saves,
submits or approves anything. The citizen reviews and saves their own version.

## Slice 1 - provider adapter and complaint drafting: DONE (pending PR merge)

- [x] 4.1 `AiProvider` interface (`app/services/ai/base.py`); `FakeProvider` (development/tests) and
  `AnthropicProvider` (real, via the Messages API)
- [x] 4.2 Validated `DraftSuggestion` (title, category, description, missing_details)
- [x] 4.3 `POST /complaints/{id}/ai/draft`: returns a suggestion, saves nothing
- [x] 4.4 `PATCH /complaints/{id}`: the citizen's edit of their draft (the "accept" step)
- [x] 4.5 Safety: ownership, input limit, per-user hourly limit, audit without content, fail-closed provider
- [x] 4.6 Tests and docs

## Slice 2 - voice to text: DONE (pending PR merge)

- [x] 4.7 `SpeechProvider` interface; `FakeSpeechProvider` (development/tests) and `OpenAIWhisperProvider`
  (Whisper-compatible `/audio/transcriptions`, works with OpenAI or a self-hosted server)
- [x] 4.7 `POST /media/{id}/ai/transcribe`: transcribes the citizen's own uploaded audio, saves nothing
- [x] 4.7 Flow: audio upload -> transcript (suggestion) -> `ai/draft` (suggestion) -> citizen `PATCH`
- [x] 4.7 Safety: ownership, audio only, 10 transcriptions/hour/user, audit without content, fail closed
- [ ] 4.7b Maithili, Bhojpuri, Magahi: Whisper is not reliable for these. Evaluate on real recordings (4.10)
  and add another provider (for example a government or AI4Bharat-based service) if needed

## Next slices (not started)

- [ ] 4.8 Document understanding: pull details from uploaded bills and documents
- [ ] 4.9 Video understanding: check evidence video content (frames, audio)
- [ ] 4.10 Evaluate on real Hindi/Maithili/Bhojpuri complaints before trusting categories
