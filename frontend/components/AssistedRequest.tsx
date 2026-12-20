"use client";

import { useState } from "react";
import { ErrorLine, StatusLine } from "@/components/Message";
import { MAX_REASON, MIN_REASON, requestAssisted } from "@/lib/api";
import { useI18n } from "@/lib/i18n";
import type { MessageKey } from "@/lib/messages";
import { reasonProblem } from "@/lib/video";

const PRESETS = ["assisted.r.dark", "assisted.r.speak", "assisted.r.afraid", "assisted.r.phone"] as const satisfies readonly MessageKey[];

/**
 * Asking for the assisted alternative when a video cannot be recorded. Only the citizen's side exists:
 * a person reviews the request later (the reviewer action is not built yet), so we promise no time.
 */
export function AssistedRequest({
  complaintId,
  status,
  hasVideo,
  onSent,
}: {
  complaintId: string;
  status: string | null;
  hasVideo: boolean;
  onSent: () => void;
}) {
  const { t, explain } = useI18n();
  const [open, setOpen] = useState(false);
  const [reason, setReason] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [message, setMessage] = useState<string | null>(null);

  // With a saved video there is nothing to ask for.
  if (hasVideo) return null;

  if (status === "pending_review") return <p className="note">{t("assisted.pending")}</p>;
  if (status === "approved") return <p className="ok">{t("assisted.approved")}</p>;
  if (status === "rejected") return <p className="note">{t("assisted.rejected")}</p>;

  async function send() {
    setError(null);
    setMessage(null);
    if (reasonProblem(reason, MIN_REASON, MAX_REASON) === "short") {
      setError(t("err.assistedShort", { min: MIN_REASON }));
      return;
    }
    setBusy(true);
    try {
      await requestAssisted(complaintId, reason.trim());
      setMessage(t("assisted.sent"));
      setOpen(false);
      onSent();
    } catch (e) {
      setError(explain(e, { 409: "err.assistedRefused", 422: "err.assistedInvalid" }));
    } finally {
      setBusy(false);
    }
  }

  return (
    <div>
      {!open ? (
        <button type="button" className="link" onClick={() => setOpen(true)}>
          {t("assisted.open")}
        </button>
      ) : (
        <fieldset>
          <p className="muted">{t("assisted.intro")}</p>
          <legend>{t("assisted.pick")}</legend>
          {PRESETS.map((key) => (
            <label key={key} className="choice">
              <input type="radio" name="assisted-reason" checked={reason === t(key)} onChange={() => setReason(t(key))} />
              {t(key)}
            </label>
          ))}
          <label htmlFor="assisted-reason-text">{t("assisted.reason")}</label>
          <textarea
            id="assisted-reason-text"
            rows={4}
            maxLength={MAX_REASON}
            value={reason}
            onChange={(e) => setReason(e.target.value)}
          />
          <div className="row">
            <button type="button" disabled={busy} onClick={() => void send()}>
              {t("assisted.send")}
            </button>
            <button type="button" className="secondary" disabled={busy} onClick={() => setOpen(false)}>
              {t("assisted.cancel")}
            </button>
          </div>
        </fieldset>
      )}
      <ErrorLine text={error} />
      <StatusLine text={message} />
    </div>
  );
}
