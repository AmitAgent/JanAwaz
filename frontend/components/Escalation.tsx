"use client";

import { useCallback, useEffect, useRef, useState } from "react";
import { ErrorLine, StatusLine } from "@/components/Message";
import * as backend from "@/lib/api";
import { useI18n } from "@/lib/i18n";
import type { MessageKey } from "@/lib/messages";
import { newIdempotencyKey, safeUrl } from "@/lib/send";
import { blockerKeys } from "@/lib/escalation";

type Preview = Awaited<ReturnType<typeof backend.getEscalationPreview>>;

interface Props {
  complaintId: string;
  onHistoryChanged: () => void;
}

/** For a sent complaint: record a reply, or draft, approve and send an escalation. */
export function Escalation({ complaintId, onHistoryChanged }: Props) {
  const { t, language, explain } = useI18n();
  const [eligibility, setEligibility] = useState<backend.Eligibility | null>(null);
  const [draft, setDraft] = useState<backend.Escalation | null>(null);
  const [preview, setPreview] = useState<Preview | null>(null);
  const [note, setNote] = useState("");
  const [checked, setChecked] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [message, setMessage] = useState<string | null>(null);
  const [kind, setKind] = useState<"official_acknowledged" | "official_reply">("official_reply");
  const [reference, setReference] = useState("");
  const [replyNote, setReplyNote] = useState("");
  // Kept after a network failure so that a retry cannot send twice.
  const keyRef = useRef("");

  const day = (iso: string) => new Date(iso).toLocaleDateString(language === "hi" ? "hi-IN" : "en-IN");

  const load = useCallback(async () => {
    const [e, all] = await Promise.all([backend.getEligibility(complaintId), backend.listEscalations(complaintId)]);
    const open = all.find((x) => x.status !== "submitted") ?? null;
    setEligibility(e);
    setDraft(open);
    setNote(open?.note ?? "");
    setChecked(false);
    setPreview(open?.status === "approved" ? await backend.getEscalationPreview(open.id) : null);
  }, [complaintId]);

  useEffect(() => {
    load().catch((e) => setError(explain(e)));
  }, [load, explain]);

  /** Runs one action, then shows what the server now says. */
  async function run(action: () => Promise<unknown>, done?: MessageKey) {
    setBusy(true);
    setError(null);
    setMessage(null);
    let failure: string | null = null;
    try {
      await action();
      if (done) setMessage(t(done));
    } catch (e) {
      failure = explain(e, { 409: "send.conflict", 422: "send.notReady", 502: "send.failed", 503: "send.unavailable" });
    }
    await load().catch(() => undefined);
    setError(failure);
    setBusy(false);
  }

  const reply = (event: React.FormEvent) => {
    event.preventDefault();
    void run(async () => {
      await backend.reportReply(complaintId, {
        kind,
        official_reference: reference.trim() || null,
        note: replyNote.trim() || null,
      });
      setReference("");
      setReplyNote("");
      onHistoryChanged();
    }, "reply.saved");
  };

  const send = (id: string, hash: string) =>
    run(async () => {
      keyRef.current ||= newIdempotencyKey();
      try {
        await backend.sendEscalation(id, hash, keyRef.current);
        keyRef.current = "";
      } catch (e) {
        if (e instanceof backend.ApiError && e.status !== 0) keyRef.current = "";
        throw e;
      } finally {
        onHistoryChanged();
      }
    }, "esc.sent");

  const facts = draft?.facts;
  const source = safeUrl(facts?.previous_source_url ?? null);
  const blockers = draft ? (preview?.blockers ?? draft.blockers) : (eligibility?.blockers ?? []);

  return (
    <>
      <section aria-labelledby="reply-h">
        <h2 id="reply-h">{t("reply.title")}</h2>
        <p className="muted">{t("reply.help")}</p>
        <form onSubmit={reply}>
          <label htmlFor="reply-kind">{t("reply.kind")}</label>
          <select id="reply-kind" value={kind} onChange={(e) => setKind(e.target.value as typeof kind)}>
            <option value="official_reply">{t("reply.reply")}</option>
            <option value="official_acknowledged">{t("reply.ack")}</option>
          </select>
          <label htmlFor="reply-ref">{t("reply.ref")}</label>
          <input id="reply-ref" maxLength={100} value={reference} onChange={(e) => setReference(e.target.value)} />
          <label htmlFor="reply-note">{t("reply.note")}</label>
          <textarea id="reply-note" rows={3} maxLength={1000} value={replyNote} onChange={(e) => setReplyNote(e.target.value)} />
          <button type="submit" className="secondary" disabled={busy}>
            {t("reply.save")}
          </button>
        </form>
      </section>

      <section aria-labelledby="esc-h">
        <h2 id="esc-h">{t("esc.title")}</h2>
        <StatusLine text={message} />
        <ErrorLine text={error} />
        {blockerKeys(blockers).map((key) => (
          <p key={key} className="note">
            {t(key)}
          </p>
        ))}

        {!draft && eligibility && (
          <>
            {eligibility.next_authority_name && <p>{t("esc.next", { name: eligibility.next_authority_name })}</p>}
            {eligibility.due_at && <p className="muted">{t("esc.dueAt", { date: day(eligibility.due_at) })}</p>}
            {eligibility.can_escalate && (
              <button type="button" disabled={busy} onClick={() => void run(() => backend.createEscalation(complaintId))}>
                {t("esc.start")}
              </button>
            )}
          </>
        )}

        {draft && facts && (
          <>
            <p>
              {t("esc.facts", {
                reference: facts.previous_reference,
                previous: facts.previous_authority_name,
                sent: day(facts.previous_sent_at),
                days: facts.previous_response_days,
                due: day(facts.previous_due_at),
                next: facts.next_authority_name,
              })}
            </p>
            {source && (
              <p>
                <a href={source} target="_blank" rel="noopener noreferrer">
                  {t("esc.source")}
                </a>
              </p>
            )}
          </>
        )}

        {draft?.status === "draft" && (
          <>
            <label htmlFor="esc-note">{t("esc.note")}</label>
            <textarea id="esc-note" rows={4} maxLength={backend.MAX_NOTE} value={note} onChange={(e) => setNote(e.target.value)} />
            <button
              type="button"
              className="secondary"
              disabled={busy || note === (draft.note ?? "")}
              onClick={() => void run(() => backend.updateEscalationNote(draft.id, note.trim() || null))}
            >
              {t("esc.saveNote")}
            </button>
            <label htmlFor="esc-noreply">
              <input id="esc-noreply" type="checkbox" checked={checked} onChange={(e) => setChecked(e.target.checked)} />{" "}
              {t("esc.noReply")}
            </label>
            <button
              type="button"
              // An unsaved note must be saved first: the citizen approves only what is stored.
              disabled={busy || !checked || !draft.review_hash || draft.blockers.length > 0 || note !== (draft.note ?? "")}
              onClick={() => void run(() => backend.approveEscalation(draft.id, draft.review_hash!))}
            >
              {t("esc.approve")}
            </button>
          </>
        )}

        {draft?.status === "approved" && (
          <>
            {draft.note && <p className="preserve">{draft.note}</p>}
            {preview?.recipient && (
              <label htmlFor="esc-confirm">
                <input id="esc-confirm" type="checkbox" checked={checked} disabled={!preview.can_submit} onChange={(e) => setChecked(e.target.checked)} />{" "}
                {t("esc.confirm", { email: preview.recipient.email })}
              </label>
            )}
            <div className="row">
              <button
                type="button"
                disabled={busy || !checked || !preview?.can_submit || !preview.send_hash}
                onClick={() => void send(draft.id, preview!.send_hash!)}
              >
                {t("esc.send")}
              </button>
              <button type="button" className="secondary" disabled={busy} onClick={() => void run(() => backend.reopenEscalation(draft.id))}>
                {t("esc.reopen")}
              </button>
            </div>
          </>
        )}
      </section>
    </>
  );
}
