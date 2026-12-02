# Phase 5 - Approval

The original plan was not in the repo. This phase was built from the project rule
"Submission: never without explicit citizen approval". See `docs/BUILD_STATUS.md` for the task list and
`docs/DECISIONS.md` for the choices made.

Flow: `GET /complaints/{id}/review` -> citizen reads it -> `POST /complaints/{id}/approve` with the
`review_hash` and `confirm: true` -> complaint is `approved` and locked -> optionally
`POST /complaints/{id}/reopen` to change it.

Not in this phase: submission (Phase 6), the review and approve screens in the frontend, and the reviewer
action for the assisted alternative.
