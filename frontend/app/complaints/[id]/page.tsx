"use client";

import Link from "next/link";
import { useParams } from "next/navigation";
import { useEffect, useState } from "react";
import { Escalation } from "@/components/Escalation";
import { Reminders } from "@/components/Reminders";
import { Evidence } from "@/components/Evidence";
import { ReviewApprove } from "@/components/ReviewApprove";
import { SendComplaint } from "@/components/SendComplaint";
import { ErrorLine, StatusLine } from "@/components/Message";
import { VoiceInput } from "@/components/VoiceInput";
import {
  ApiError,
  CATEGORIES,
  type Complaint,
  type Suggestion,
  getComplaint,
  suggestDraft,
  updateComplaint,
} from "@/lib/api";
import { useRequireLogin } from "@/lib/auth";
import { useI18n } from "@/lib/i18n";
import type { MessageKey } from "@/lib/messages";
import { appendText } from "@/lib/voice";

interface Form {
  category: string;
  title: string;
  description: string;
}

const toForm = (c: Complaint): Form => ({
  category: c.category ?? "",
  title: c.title ?? "",
  description: c.description ?? "",
});

export default function ComplaintEditor() {
  const { t, language, explain } = useI18n();
  const allowed = useRequireLogin();
  const { id } = useParams<{ id: string }>();

  const [complaint, setComplaint] = useState<Complaint | null>(null);
  // Bumped when a reply or escalation changes the sending history, to reload it.
  const [history, setHistory] = useState(0);
  const [notFound, setNotFound] = useState(false);
  const [form, setForm] = useState<Form>({ category: "", title: "", description: "" });
  const [saved, setSaved] = useState<Form>({ category: "", title: "", description: "" });

  const [own, setOwn] = useState("");
  const [suggestion, setSuggestion] = useState<Suggestion | null>(null);
  const [suggesting, setSuggesting] = useState(false);
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [message, setMessage] = useState<string | null>(null);

  useEffect(() => {
    if (!allowed) return;
    getComplaint(id)
      .then((c) => {
        setComplaint(c);
        setForm(toForm(c));
        setSaved(toForm(c));
      })
      .catch((e) => {
        if (e instanceof ApiError && e.status === 404) setNotFound(true);
        else setError(explain(e));
      });
  }, [allowed, id, explain]);

  const dirty = form.category !== saved.category || form.title !== saved.title || form.description !== saved.description;
  const locked = complaint !== null && complaint.status !== "draft";

  function change(field: keyof Form, value: string) {
    setForm((f) => ({ ...f, [field]: value }));
    setMessage(null);
  }

  async function suggest() {
    setSuggesting(true);
    setError(null);
    setSuggestion(null);
    try {
      const result = await suggestDraft(id, own.trim(), language);
      setSuggestion(result.suggestion);
    } catch (e) {
      setError(explain(e, { 502: "err.ai", 503: "err.ai" }));
    } finally {
      setSuggesting(false);
    }
  }

  function useSuggestion() {
    if (!suggestion) return;
    // Fills the form only. Nothing is saved until the citizen presses Save.
    setForm({ category: suggestion.category, title: suggestion.title, description: suggestion.description });
    setSuggestion(null);
    setMessage(null);
  }

  async function save(event: React.FormEvent) {
    event.preventDefault();
    setSaving(true);
    setError(null);
    setMessage(null);
    try {
      const updated = await updateComplaint(id, {
        category: form.category || null,
        title: form.title.trim() || null,
        description: form.description.trim() || null,
      });
      setComplaint(updated);
      setForm(toForm(updated));
      setSaved(toForm(updated));
      setMessage(t("editor.saved"));
    } catch (e) {
      setError(explain(e));
    } finally {
      setSaving(false);
    }
  }

  if (!allowed) return <p>{t("common.loading")}</p>;
  if (notFound) {
    return (
      <>
        <h1>{t("editor.title")}</h1>
        <p>{t("editor.notFound")}</p>
        <Link href="/dashboard">{t("common.back")}</Link>
      </>
    );
  }
  if (!complaint) return error ? <ErrorLine text={error} /> : <p>{t("common.loading")}</p>;

  return (
    <>
      <p>
        <Link href="/dashboard">← {t("common.back")}</Link>
      </p>
      <h1>{t("editor.title")}</h1>
      <p>
        <span className={`badge ${complaint.status}`}>{t(`status.${complaint.status}` as MessageKey)}</span>
      </p>

      {locked ? (
        <>
          <p className="note">{t("editor.locked")}</p>
          <h2>{complaint.title}</h2>
          <p className="preserve">{complaint.description}</p>
        </>
      ) : (
        <>
          <section aria-labelledby="own-h">
            <h2 id="own-h">{t("editor.describe")}</h2>
            <p className="muted" id="own-help">
              {t("editor.describeHelp")}
            </p>
            <textarea
              aria-labelledby="own-h"
              aria-describedby="own-help"
              rows={6}
              maxLength={5000}
              value={own}
              onChange={(e) => setOwn(e.target.value)}
              lang={language}
            />
            <VoiceInput complaintId={complaint.id} onText={(text) => setOwn((previous) => appendText(previous, text, 5000))} />
            <p className="muted">{t("editor.privacy")}</p>
            <button type="button" disabled={suggesting || !own.trim()} onClick={() => void suggest()}>
              {suggesting ? t("editor.suggesting") : t("editor.suggest")}
            </button>
          </section>

          {suggestion && (
            <section className="suggestion" aria-labelledby="sug-h">
              <h2 id="sug-h">{t("editor.suggestionTitle")}</h2>
              <p className="note">{t("editor.suggestionNote")}</p>
              <p>
                <strong>{t(`category.${suggestion.category}` as MessageKey)}</strong>
              </p>
              <p>
                <strong>{suggestion.title}</strong>
              </p>
              <p className="preserve">{suggestion.description}</p>
              {suggestion.missing_details.length > 0 && (
                <>
                  <p>{t("editor.missing")}</p>
                  <ul>
                    {suggestion.missing_details.map((q) => (
                      <li key={q}>{q}</li>
                    ))}
                  </ul>
                </>
              )}
              <div className="row">
                <button type="button" onClick={useSuggestion}>
                  {t("editor.use")}
                </button>
                <button type="button" className="secondary" onClick={() => setSuggestion(null)}>
                  {t("editor.discard")}
                </button>
              </div>
            </section>
          )}

          <form onSubmit={save}>
            <label htmlFor="category">{t("editor.category")}</label>
            <select id="category" value={form.category} onChange={(e) => change("category", e.target.value)}>
              <option value="">{t("editor.categoryChoose")}</option>
              {CATEGORIES.map((c) => (
                <option key={c} value={c}>
                  {t(`category.${c}` as MessageKey)}
                </option>
              ))}
            </select>
            <label htmlFor="title">{t("editor.fieldTitle")}</label>
            <input id="title" maxLength={200} value={form.title} onChange={(e) => change("title", e.target.value)} lang={language} />
            <label htmlFor="description">{t("editor.fieldDescription")}</label>
            <textarea
              id="description"
              rows={10}
              maxLength={10000}
              value={form.description}
              onChange={(e) => change("description", e.target.value)}
              lang={language}
            />
            {dirty && <p className="muted">{t("editor.unsaved")}</p>}
            <ErrorLine text={error} />
            <StatusLine text={message} />
            <button type="submit" disabled={saving || !dirty}>
              {saving ? t("editor.saving") : t("editor.save")}
            </button>
          </form>
          <Evidence complaintId={complaint.id} />
          <p className="note">{t("editor.next")}</p>
        </>
      )}
      <ReviewApprove
        complaint={complaint}
        dirty={dirty}
        onChanged={(c) => {
          setComplaint(c);
          setForm(toForm(c));
          setSaved(toForm(c));
        }}
      />
      {complaint.status === "submitted" && (
        <>
          <Reminders complaintId={complaint.id} />
          <Escalation complaintId={complaint.id} onHistoryChanged={() => setHistory((n) => n + 1)} />
        </>
      )}
      <SendComplaint
        key={history}
        complaint={complaint}
        onChanged={(c) => {
          setComplaint(c);
          setForm(toForm(c));
          setSaved(toForm(c));
        }}
      />
    </>
  );
}
