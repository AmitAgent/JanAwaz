"use client";

import { useState } from "react";
import { ErrorLine, StatusLine } from "@/components/Message";
import { ApiError, type Complaint, type ReviewOut, approveComplaint, getReview, reopenComplaint } from "@/lib/api";
import { useI18n } from "@/lib/i18n";
import type { MessageKey } from "@/lib/messages";
import { assistedMessageKey, missingMessageKey } from "@/lib/review";

interface Props {
  complaint: Complaint;
  /** true while the form has changes that are not saved yet */
  dirty: boolean;
  onChanged: (complaint: Complaint) => void;
}

/**
 * Review and approve a draft, or reopen an approved one. Approving sends nothing: the server only
 * records the approval of exactly what was shown (review_hash). Sending is a separate step.
 */
export function ReviewApprove({ complaint, dirty, onChanged }: Props) {
  const { t, explain } = useI18n();
  const [open, setOpen] = useState(false);
  const [review, setReview] = useState<ReviewOut | null>(null);
  const [loading, setLoading] = useState(false);
  const [checked, setChecked] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [message, setMessage] = useState<string | null>(null);

  /** Loads a fresh review. Returns an error text, or null when it worked. */
  async function load(): Promise<string | null> {
    setLoading(true);
    setChecked(false);
    try {
      setReview(await getReview(complaint.id));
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
    setError(await load());
  }

  async function approve() {
    if (!review) return;
    setBusy(true);
    setError(null);
    setMessage(null);
    try {
      const approved = await approveComplaint(complaint.id, review.review_hash);
      setOpen(false);
      setReview(null);
      setChecked(false);
      onChanged(approved);
      setMessage(t("review.approved"));
    } catch (e) {
      const text = explain(e, { 409: "review.changed", 422: "review.notReady" });
      // The complaint changed, or something is missing: show the citizen the current state.
      if (e instanceof ApiError && (e.status === 409 || e.status === 422)) await load();
      setError(text);
    } finally {
      setBusy(false);
    }
  }

  async function reopen() {
    setBusy(true);
    setError(null);
    setMessage(null);
    try {
      const reopened = await reopenComplaint(complaint.id);
      onChanged(reopened);
      setMessage(t("review.reopened"));
    } catch (e) {
      setError(explain(e));
    } finally {
      setBusy(false);
    }
  }

  if (complaint.status === "submitted") return null;

  if (complaint.status === "approved") {
    return (
      <section aria-labelledby="review-h">
        <h2 id="review-h">{t("status.approved")}</h2>
        <StatusLine text={message} />
        <p className="note">{t("review.approvedNote")}</p>
        <p className="muted">{t("review.reopenNote")}</p>
        <ErrorLine text={error} />
        <button type="button" className="secondary" disabled={busy} onClick={() => void reopen()}>
          {busy ? t("review.reopening") : t("review.reopen")}
        </button>
      </section>
    );
  }

  if (!open) {
    return (
      <section aria-labelledby="review-h">
        <h2 id="review-h">{t("review.title")}</h2>
        {dirty && <p className="note">{t("review.unsaved")}</p>}
        <StatusLine text={message} />
        <ErrorLine text={error} />
        <button type="button" onClick={() => void start()}>
          {t("review.open")}
        </button>
      </section>
    );
  }

  const assisted = review ? assistedMessageKey(review.evidence.assisted_alternative_status) : null;
  const canApprove = review !== null && review.ready && !dirty && !busy && !loading;

  return (
    <section aria-labelledby="review-h">
      <h2 id="review-h">{t("review.title")}</h2>
      <p className="note">{t("review.intro")}</p>
      {loading && <p>{t("common.loading")}</p>}

      {review && (
        <>
          {review.connection && (
            <p>
              {t("review.connection", { discom: review.connection.discom, ca: review.connection.ca_number })}
            </p>
          )}
          <p>
            <strong>
              {review.complaint.category ? t(`category.${review.complaint.category}` as MessageKey) : "—"}
            </strong>
          </p>
          <h3>{review.complaint.title || "—"}</h3>
          <p className="preserve">{review.complaint.description || "—"}</p>
          <p>
            {t("review.files", { videos: review.evidence.video_count, documents: review.evidence.document_count })}
          </p>
          {assisted && <p className="note">{t(assisted)}</p>}

          {review.missing.length > 0 && (
            <>
              <p>{t("review.missingTitle")}</p>
              <ul>
                {review.missing.map((reason) => (
                  <li key={reason}>{t(missingMessageKey(reason))}</li>
                ))}
              </ul>
            </>
          )}
          {dirty && <p className="note">{t("review.unsaved")}</p>}

          <label htmlFor="review-confirm">
            <input
              id="review-confirm"
              type="checkbox"
              checked={checked}
              disabled={!canApprove}
              onChange={(e) => setChecked(e.target.checked)}
            />{" "}
            {t("review.confirm")}
          </label>
        </>
      )}

      <ErrorLine text={error} />
      <div className="row">
        <button type="button" disabled={!canApprove || !checked} onClick={() => void approve()}>
          {busy ? t("review.approving") : t("review.approve")}
        </button>
        <button type="button" className="secondary" disabled={busy || loading} onClick={() => void start()}>
          {t("review.again")}
        </button>
        <button type="button" className="secondary" disabled={busy} onClick={() => setOpen(false)}>
          {t("review.close")}
        </button>
      </div>
    </section>
  );
}
