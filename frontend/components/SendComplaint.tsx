"use client";

import { useEffect, useRef, useState } from "react";
import { ErrorLine, StatusLine } from "@/components/Message";
import {
  ApiError,
  type Complaint,
  type SendPreview,
  type Submission,
  getComplaint,
  getSendPreview,
  listSubmissions,
  sendComplaint,
} from "@/lib/api";
import { formatSize } from "@/lib/files";
import { useI18n } from "@/lib/i18n";
import {
  attachmentKindKey,
  blockerMessageKey,
  eventMessageKey,
  newIdempotencyKey,
  safeUrl,
  statusMessageKey,
} from "@/lib/send";

interface Props {
  complaint: Complaint;
  onChanged: (complaint: Complaint) => void;
}

/**
 * Send an approved complaint: shows who it goes to and what goes with it, asks the citizen to
 * confirm once more, then sends it exactly once (idempotency key). Also lists the sending history.
 */
export function SendComplaint({ complaint, onChanged }: Props) {
  const { t, language, explain } = useI18n();
  const [open, setOpen] = useState(false);
  const [preview, setPreview] = useState<SendPreview | null>(null);
  const [submissions, setSubmissions] = useState<Submission[]>([]);
  const [loading, setLoading] = useState(false);
  const [checked, setChecked] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [message, setMessage] = useState<string | null>(null);
  // One key per send attempt. It is kept when the network failed (the outcome is unknown, so a
  // retry must not send twice) and replaced after every answer from the server.
  const keyRef = useRef("");

  const status = complaint.status;
  const when = (iso: string) => new Date(iso).toLocaleString(language === "hi" ? "hi-IN" : "en-IN");

  async function refreshSubmissions() {
    try {
      setSubmissions(await listSubmissions(complaint.id));
    } catch {
      /* the history is extra information: the rest of the screen still works without it */
    }
  }

  useEffect(() => {
    if (status !== "approved" && status !== "submitted") return;
    listSubmissions(complaint.id)
      .then(setSubmissions)
      .catch(() => undefined);
  }, [complaint.id, status]);

  /** Loads a fresh preview. Returns an error text, or null when it worked. */
  async function loadPreview(): Promise<string | null> {
    setLoading(true);
    setChecked(false);
    try {
      setPreview(await getSendPreview(complaint.id));
      return null;
    } catch (e) {
      return explain(e);
    } finally {
      setLoading(false);
    }
  }

  async function start() {
    setOpen(true);
    setMessage(null);
    setError(null);
    setError(await loadPreview());
  }

  async function send() {
    if (!preview?.send_hash) return;
    if (!keyRef.current) keyRef.current = newIdempotencyKey();
    setBusy(true);
    setError(null);
    setMessage(null);
    try {
      await sendComplaint(complaint.id, preview.send_hash, keyRef.current);
      keyRef.current = "";
      setOpen(false);
      setPreview(null);
      setChecked(false);
      await getComplaint(complaint.id).then(onChanged).catch(() => undefined);
      await refreshSubmissions();
      setMessage(t("send.done"));
    } catch (e) {
      const text = explain(e, {
        409: "send.conflict",
        422: "send.notReady",
        502: "send.failed",
        503: "send.unavailable",
      });
      if (e instanceof ApiError && e.status !== 0) keyRef.current = "";
      if (e instanceof ApiError && (e.status === 409 || e.status === 422)) {
        // Something changed: show the citizen the current state instead of the old one.
        await getComplaint(complaint.id).then(onChanged).catch(() => undefined);
        await loadPreview();
      }
      await refreshSubmissions();
      setError(text);
    } finally {
      setBusy(false);
    }
  }

  if (status !== "approved" && status !== "submitted") return null;

  const history =
    submissions.length > 0 ? (
      <>
        <h3>{t("send.history")}</h3>
        <ul className="plain">
          {submissions.map((s) => {
            const statusKey = statusMessageKey(s.status);
            const source = safeUrl(s.recipient_source_url);
            return (
              <li key={s.id}>
                <p>
                  <strong>{statusKey ? t(statusKey) : s.status}</strong>
                </p>
                <p>{t("send.reference", { reference: s.reference })}</p>
                <p>{t("send.sentTo", { name: s.recipient_name, email: s.recipient_email })}</p>
                <p className="muted">
                  {t("send.sentAt", { date: when(s.sent_at ?? s.created_at) })}
                  {source && (
                    <>
                      {" · "}
                      <a href={source} target="_blank" rel="noopener noreferrer">
                        {t("send.source")}
                      </a>
                    </>
                  )}
                </p>
                {s.acknowledged && <p className="note">{t("send.acknowledged")}</p>}
                {s.delivery_problem && <p className="note">{t("send.deliveryProblem")}</p>}
                {s.events.length > 0 && (
                  <>
                    <p>{t("send.events")}</p>
                    <ul>
                      {s.events.map((event) => (
                        <li key={event.id}>
                          {t(eventMessageKey(event.kind))} · {when(event.created_at)}
                          {event.official_reference && (
                            <> · {t("send.eventRef", { reference: event.official_reference })}</>
                          )}
                        </li>
                      ))}
                    </ul>
                  </>
                )}
              </li>
            );
          })}
        </ul>
      </>
    ) : null;

  if (status === "submitted") {
    return (
      <section aria-labelledby="send-h">
        <h2 id="send-h">{t("status.submitted")}</h2>
        <StatusLine text={message} />
        <ErrorLine text={error} />
        {history}
      </section>
    );
  }

  if (!open) {
    return (
      <section aria-labelledby="send-h">
        <h2 id="send-h">{t("send.title")}</h2>
        <p className="note">{t("send.intro")}</p>
        <StatusLine text={message} />
        <ErrorLine text={error} />
        <button type="button" onClick={() => void start()}>
          {t("send.open")}
        </button>
        {history}
      </section>
    );
  }

  const canSend = preview !== null && preview.can_submit && !!preview.send_hash && !busy && !loading;
  const source = safeUrl(preview?.recipient?.official_source_url ?? null);

  return (
    <section aria-labelledby="send-h">
      <h2 id="send-h">{t("send.title")}</h2>
      <p className="note">{t("send.intro")}</p>
      {loading && <p>{t("common.loading")}</p>}

      {preview && (
        <>
          {preview.recipient ? (
            <>
              <p>{t("send.to", { name: preview.recipient.name, email: preview.recipient.email })}</p>
              <p className="muted">
                {t("send.verified", {
                  date: new Date(preview.recipient.verified_on).toLocaleDateString(
                    language === "hi" ? "hi-IN" : "en-IN",
                  ),
                })}
                {source && (
                  <>
                    {" · "}
                    <a href={source} target="_blank" rel="noopener noreferrer">
                      {t("send.source")}
                    </a>
                  </>
                )}
              </p>
            </>
          ) : (
            <p className="note">{t("send.noRecipient")}</p>
          )}

          <h3>{complaint.title}</h3>
          <p className="preserve">{complaint.description}</p>

          <h3>{t("send.attachments")}</h3>
          {preview.attachments.length === 0 ? (
            <p className="muted">{t("send.noAttachments")}</p>
          ) : (
            <ul className="plain">
              {preview.attachments.map((a) => (
                <li key={`${a.kind}-${a.sha256}`}>
                  {t("send.attachment", {
                    kind: t(attachmentKindKey(a.kind)),
                    size: formatSize(a.size_bytes),
                    state: t(a.attached ? "send.attached" : "send.notAttached"),
                  })}
                </li>
              ))}
            </ul>
          )}

          {preview.blockers.length > 0 && (
            <>
              <p>{t("send.blockedTitle")}</p>
              <ul className="muted">
                {preview.blockers.map((blocker) => {
                  const key = blockerMessageKey(blocker);
                  return (
                    <li key={blocker} lang={key ? undefined : "en"}>
                      {key ? t(key) : blocker}
                    </li>
                  );
                })}
              </ul>
            </>
          )}

          <label htmlFor="send-confirm">
            <input
              id="send-confirm"
              type="checkbox"
              checked={checked}
              disabled={!canSend}
              onChange={(e) => setChecked(e.target.checked)}
            />{" "}
            {t("send.confirm")}
          </label>
        </>
      )}

      <ErrorLine text={error} />
      <div className="row">
        <button type="button" disabled={!canSend || !checked} onClick={() => void send()}>
          {busy ? t("send.sending") : t("send.send")}
        </button>
        <button type="button" className="secondary" disabled={busy || loading} onClick={() => void start()}>
          {t("review.again")}
        </button>
        <button type="button" className="secondary" disabled={busy} onClick={() => setOpen(false)}>
          {t("review.close")}
        </button>
      </div>
      {history}
    </section>
  );
}
