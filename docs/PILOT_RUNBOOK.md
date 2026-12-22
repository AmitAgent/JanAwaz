# Supervised pilot runbook (Phase 7.5)

A small, watched test with invited people. JanAwaz is independent and cannot promise any outcome.

## 1. Do not start until all of these are true

- [ ] A real login-code sender exists. **None is built yet:** outside `APP_ENV=development` login answers
      503, so people other than the operator cannot take part. Never run a shared server in development
      mode: it uses a public secret and prints login codes in the log.
- [ ] A recipient is verified on an official page and added to `RECIPIENTS_FILE`.
- [ ] Real SMTP sending is tested with an inbox you control, including a failed send.
- [ ] Real AI and speech keys are tested, in Hindi too.
- [ ] A native speaker from Bihar has read every Hindi line in `frontend/lib/messages.ts`.
- [ ] Video recording is tried on real phones.
- [ ] Participants have read what is stored, who sees it, what goes to AI and speech services, and how to
      leave. A lawyer has checked this text.
- [ ] Database and media folder are backed up, and one restore has been tried.
- [ ] Open items in `SECURITY_REVIEW.md` are each fixed or accepted in writing.
- [ ] Rules (deadlines) are added only if checked. Without them there are no reminders or escalations.

## 2. Switches (restart after a change)

| Setting | Use |
|---|---|
| `PILOT_INVITED_CONTACTS` | Comma-separated emails and mobiles that may log in. Removing one also ends its session. Empty means everyone |
| `SENDING_ENABLED` | `false` stops every complaint and escalation send (503). Drafting and reading still work |

Set the invite list before the first invite. Someone not on it is told JanAwaz is invite only.
The preview screen does not yet say that sending is paused: tell participants yourself.
Reminders go only to the citizen and are not stopped by the switch; do not run the job to stop them.

## 3. Every day

```bash
cd backend && source .venv/bin/activate
python -m app.jobs.pilot_status          # exit code 1 = something needs you
python -m app.jobs.review_exceptions list
python -m app.jobs.send_reminders --dry-run   # then without --dry-run
```

Point an uptime monitor at `GET /health/ready` (200 only when the database answers).

| Line in the status output | What to do |
|---|---|
| sends stuck as pending | Check the mail provider's log for the message. Do not send again until you know it did not go |
| sends failed | Check SMTP settings and the provider; tell the participant |
| reminder emails stuck or failed | Check SMTP; the notice is still in the app |
| video exception requests waiting | Review with `review_exceptions`, then tell the participant |

## 4. If something goes wrong

1. Wrong recipient, wrong content or unexpected sending: set `SENDING_ENABLED=false` and restart.
2. Possible data exposure: stop the server, keep the logs, tell affected people, then fix.
3. Write down what happened, when, and what you changed. Never copy complaint text or codes into notes.

## 5. Ending or widening the pilot

Stop to review after the first few cases. Check: did people understand the next step, were AI drafts
corrected, did any status claim more than was known? Widen only after serious problems are fixed.
