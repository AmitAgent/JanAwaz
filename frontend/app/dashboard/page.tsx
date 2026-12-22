"use client";

import Link from "next/link";
import { useCallback, useEffect, useState } from "react";
import { Reminders } from "@/components/Reminders";
import { ErrorLine } from "@/components/Message";
import {
  type Complaint,
  type Connection,
  type Discom,
  linkConnection,
  listComplaints,
  listConnections,
} from "@/lib/api";
import { useRequireLogin } from "@/lib/auth";
import { useI18n } from "@/lib/i18n";
import type { MessageKey } from "@/lib/messages";

export default function Dashboard() {
  const { t, language, explain } = useI18n();
  const allowed = useRequireLogin();

  const [connections, setConnections] = useState<Connection[] | null>(null);
  const [complaints, setComplaints] = useState<Complaint[] | null>(null);
  const [error, setError] = useState<string | null>(null);

  const [discom, setDiscom] = useState<Discom>("SBPDCL");
  const [ca, setCa] = useState("");
  const [adding, setAdding] = useState(false);
  const [addError, setAddError] = useState<string | null>(null);

  const load = useCallback(async () => {
    try {
      const [c, k] = await Promise.all([listConnections(), listComplaints()]);
      setConnections(c);
      setComplaints(k);
      setError(null);
    } catch (e) {
      setError(explain(e));
    }
  }, [explain]);

  useEffect(() => {
    if (allowed) void load();
  }, [allowed, load]);

  async function add(event: React.FormEvent) {
    event.preventDefault();
    setAdding(true);
    setAddError(null);
    try {
      await linkConnection(discom, ca.trim());
      setCa("");
      await load();
    } catch (e) {
      setAddError(explain(e, { 422: "err.invalidCa" }));
    } finally {
      setAdding(false);
    }
  }

  if (!allowed) return <p>{t("common.loading")}</p>;

  const caById = new Map((connections ?? []).map((c) => [c.id, c]));
  const date = (iso: string) => new Date(iso).toLocaleDateString(language === "hi" ? "hi-IN" : "en-IN");

  return (
    <>
      <h1>{t("dash.title")}</h1>
      <ErrorLine text={error} />
      <Reminders />
      {connections === null || complaints === null ? (
        !error && <p>{t("common.loading")}</p>
      ) : (
        <>
          <section aria-labelledby="complaints-h">
            <h2 id="complaints-h">{t("dash.complaints")}</h2>
            {connections.length > 0 ? (
              <Link className="button" href="/complaints/new">
                {t("dash.newComplaint")}
              </Link>
            ) : (
              <p className="note">{t("dash.needConnection")}</p>
            )}
            {complaints.length === 0 ? (
              <p>{t("dash.noComplaints")}</p>
            ) : (
              <ul className="cards">
                {complaints.map((c) => (
                  <li key={c.id}>
                    <Link href={`/complaints/${c.id}`}>
                      <strong>{c.title || t("dash.untitled")}</strong>
                      <span className={`badge ${c.status}`}>{t(`status.${c.status}` as MessageKey)}</span>
                      <span className="muted">
                        {c.connection_id && caById.get(c.connection_id)
                          ? `${caById.get(c.connection_id)?.discom} · ${caById.get(c.connection_id)?.ca_number_normalized} · `
                          : ""}
                        {t("common.date", { date: date(c.created_at) })}
                      </span>
                    </Link>
                  </li>
                ))}
              </ul>
            )}
          </section>

          <section aria-labelledby="connections-h">
            <h2 id="connections-h">{t("dash.connections")}</h2>
            {connections.length === 0 ? (
              <p>{t("dash.noConnections")}</p>
            ) : (
              <ul className="plain">
                {connections.map((c) => (
                  <li key={c.id}>
                    {t(`dash.discom.${c.discom}` as MessageKey)} · {c.ca_number_normalized}
                  </li>
                ))}
              </ul>
            )}
            <form onSubmit={add}>
              <h3>{t("dash.addConnection")}</h3>
              <label htmlFor="discom">{t("dash.discom")}</label>
              <select id="discom" value={discom} onChange={(e) => setDiscom(e.target.value as Discom)}>
                <option value="SBPDCL">{t("dash.discom.SBPDCL")}</option>
                <option value="NBPDCL">{t("dash.discom.NBPDCL")}</option>
              </select>
              <label htmlFor="ca">{t("dash.ca")}</label>
              <input
                id="ca"
                required
                maxLength={64}
                value={ca}
                onChange={(e) => setCa(e.target.value)}
                inputMode="numeric"
                aria-describedby="ca-help"
              />
              <p id="ca-help" className="muted">
                {t("dash.caHelp")}
              </p>
              <ErrorLine text={addError} />
              <button type="submit" disabled={adding || !ca.trim()}>
                {adding ? t("dash.adding") : t("dash.add")}
              </button>
            </form>
          </section>
        </>
      )}
    </>
  );
}
