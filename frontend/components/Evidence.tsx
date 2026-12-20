"use client";

import { useCallback, useEffect, useState } from "react";
import { ErrorLine, StatusLine } from "@/components/Message";
import { AssistedRequest } from "@/components/AssistedRequest";
import { VideoRecorder } from "@/components/VideoRecorder";
import {
  MAX_DOCUMENTS,
  MAX_VIDEOS,
  MAX_DOCUMENT_MB,
  type EvidenceSummary,
  type MediaItem,
  deleteMedia,
  getEvidence,
  listMedia,
  uploadDocument,
} from "@/lib/api";
import { DOCUMENT_TYPES, documentProblem, formatSize } from "@/lib/files";
import { useI18n } from "@/lib/i18n";

/** Evidence for a draft complaint: live video recording (never deletable) and document upload. */
export function Evidence({ complaintId }: { complaintId: string }) {
  const { t, language, explain } = useI18n();
  const [summary, setSummary] = useState<EvidenceSummary | null>(null);
  const [documents, setDocuments] = useState<MediaItem[]>([]);
  const [videos, setVideos] = useState<MediaItem[]>([]);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [message, setMessage] = useState<string | null>(null);

  const refresh = useCallback(async () => {
    const [s, items] = await Promise.all([getEvidence(complaintId), listMedia(complaintId)]);
    setSummary(s);
    setDocuments(items.filter((m) => m.kind === "document"));
    setVideos(items.filter((m) => m.kind === "video"));
  }, [complaintId]);

  useEffect(() => {
    refresh().catch((e) => setError(explain(e)));
  }, [refresh, explain]);

  const date = (iso: string) => new Date(iso).toLocaleDateString(language === "hi" ? "hi-IN" : "en-IN");
  const typeLabel = (m: MediaItem) => t(m.content_type === "application/pdf" ? "evidence.type.pdf" : "evidence.type.image");

  async function onChoose(event: React.ChangeEvent<HTMLInputElement>) {
    const input = event.target;
    const file = input.files?.[0];
    input.value = ""; // lets the same file be chosen again later
    if (!file) return;
    setError(null);
    setMessage(null);
    const problem = documentProblem(file, MAX_DOCUMENT_MB);
    if (problem) {
      setError(t(problem === "type" ? "err.fileType" : "err.fileTooBig"));
      return;
    }
    setBusy(true);
    try {
      await uploadDocument(complaintId, file);
      await refresh();
      setMessage(t("evidence.uploaded"));
    } catch (e) {
      setError(explain(e, { 409: "err.fileLimit", 413: "err.fileTooBig", 415: "err.fileType", 422: "err.fileInvalid" }));
    } finally {
      setBusy(false);
    }
  }

  async function remove(id: string) {
    setBusy(true);
    setError(null);
    setMessage(null);
    try {
      await deleteMedia(id);
      await refresh();
      setMessage(t("evidence.deleted"));
    } catch (e) {
      setError(explain(e));
    } finally {
      setBusy(false);
    }
  }

  return (
    <section aria-labelledby="evidence-h">
      <h2 id="evidence-h">{t("evidence.title")}</h2>
      {summary && (
        <p className={summary.evidence_requirement_met ? "" : "note"}>
          {t(summary.evidence_requirement_met ? "evidence.met" : "evidence.notMet")}
        </p>
      )}

      <h3>{t("video.title")}</h3>
      {videos.length > 0 && (
        <>
          <h4>{t("video.saved")}</h4>
          <ul className="plain">
            {videos.map((m) => (
              <li key={m.id}>{t("video.item", { size: formatSize(m.size_bytes), date: date(m.created_at) })}</li>
            ))}
          </ul>
          <p className="muted">{t("video.kept")}</p>
        </>
      )}
      {videos.length < MAX_VIDEOS ? (
        <VideoRecorder complaintId={complaintId} onUploaded={() => void refresh().catch((e) => setError(explain(e)))} />
      ) : (
        <p className="muted">{t("video.limit")}</p>
      )}
      <AssistedRequest
        complaintId={complaintId}
        status={summary?.assisted_alternative_status ?? null}
        hasVideo={videos.length > 0}
        onSent={() => void refresh().catch((e) => setError(explain(e)))}
      />

      <h3>{t("evidence.docsTitle")}</h3>
      <p className="muted" id="docs-help">
        {t("evidence.docsHelp", { mb: MAX_DOCUMENT_MB, max: MAX_DOCUMENTS })}
      </p>
      {documents.length === 0 ? (
        <p className="muted">{t("evidence.none")}</p>
      ) : (
        <ul className="plain">
          {documents.map((m) => (
            <li key={m.id} className="row">
              <span>
                {typeLabel(m)} · {formatSize(m.size_bytes)} · {date(m.created_at)}
              </span>
              <button type="button" className="secondary" disabled={busy} onClick={() => void remove(m.id)}>
                {t("evidence.delete")}
              </button>
            </li>
          ))}
        </ul>
      )}

      <label htmlFor="document-file">{busy ? t("evidence.uploading") : t("evidence.add")}</label>
      <input
        id="document-file"
        type="file"
        accept={DOCUMENT_TYPES.join(",")}
        aria-describedby="docs-help"
        disabled={busy || documents.length >= MAX_DOCUMENTS}
        onChange={(e) => void onChoose(e)}
      />
      <ErrorLine text={error} />
      <StatusLine text={message} />
    </section>
  );
}
