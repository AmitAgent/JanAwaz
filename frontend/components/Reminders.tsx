"use client";

import Link from "next/link";
import { useEffect, useState } from "react";
import { type Reminder, listReminders } from "@/lib/api";
import { useI18n } from "@/lib/i18n";

/** Notices that a verified response time has passed. Nothing was sent to the authority. */
export function Reminders({ complaintId }: { complaintId?: string }) {
  const { t, language } = useI18n();
  const [items, setItems] = useState<Reminder[]>([]);

  useEffect(() => {
    // Extra information: the page still works if this cannot be loaded.
    listReminders(complaintId)
      .then(setItems)
      .catch(() => undefined);
  }, [complaintId]);

  if (items.length === 0) return null;
  return (
    <section aria-labelledby="rem-h">
      <h2 id="rem-h">{t("reminder.title")}</h2>
      <ul className="plain">
        {items.map((r) => (
          <li key={r.id}>
            <p>
              {t("reminder.text", {
                authority: r.authority_name,
                days: r.response_days,
                date: new Date(r.due_at).toLocaleDateString(language === "hi" ? "hi-IN" : "en-IN"),
                reference: r.reference,
              })}
            </p>
            {!complaintId && <Link href={`/complaints/${r.complaint_id}`}>{t("reminder.open")}</Link>}
          </li>
        ))}
      </ul>
    </section>
  );
}
