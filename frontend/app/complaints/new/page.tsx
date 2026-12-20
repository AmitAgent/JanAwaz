"use client";

import Link from "next/link";
import { useRouter } from "next/navigation";
import { useEffect, useState } from "react";
import { ErrorLine } from "@/components/Message";
import { type Connection, createComplaint, listConnections } from "@/lib/api";
import { useRequireLogin } from "@/lib/auth";
import { useI18n } from "@/lib/i18n";
import type { MessageKey } from "@/lib/messages";

export default function NewComplaint() {
  const { t, explain } = useI18n();
  const allowed = useRequireLogin();
  const router = useRouter();

  const [connections, setConnections] = useState<Connection[] | null>(null);
  const [choice, setChoice] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    if (!allowed) return;
    listConnections()
      .then((list) => {
        setConnections(list);
        if (list.length === 1) setChoice(list[0].id);
      })
      .catch((e) => setError(explain(e)));
  }, [allowed, explain]);

  async function start(event: React.FormEvent) {
    event.preventDefault();
    setBusy(true);
    setError(null);
    try {
      const complaint = await createComplaint(choice);
      router.push(`/complaints/${complaint.id}`);
    } catch (e) {
      setError(explain(e, { 429: "err.drafts" }));
      setBusy(false);
    }
  }

  if (!allowed) return <p>{t("common.loading")}</p>;

  return (
    <>
      <h1>{t("new.title")}</h1>
      <ErrorLine text={error} />
      {connections === null ? (
        !error && <p>{t("common.loading")}</p>
      ) : connections.length === 0 ? (
        <>
          <p>{t("new.none")}</p>
          <Link className="button" href="/dashboard">
            {t("new.addLink")}
          </Link>
        </>
      ) : (
        <form onSubmit={start}>
          <fieldset>
            <legend>{t("new.choose")}</legend>
            {connections.map((c) => (
              <label className="choice" key={c.id}>
                <input type="radio" name="connection" checked={choice === c.id} onChange={() => setChoice(c.id)} />
                {t(`dash.discom.${c.discom}` as MessageKey)} · {c.ca_number_normalized}
              </label>
            ))}
          </fieldset>
          <button type="submit" disabled={busy || !choice}>
            {busy ? t("new.starting") : t("new.start")}
          </button>
        </form>
      )}
    </>
  );
}
