"use client";

import Link from "next/link";
import { useAuth } from "@/lib/auth";
import { useI18n } from "@/lib/i18n";

export default function Home() {
  const { t } = useI18n();
  const { ready, loggedIn } = useAuth();
  return (
    <>
      <h1>{t("home.title")}</h1>
      <p className="lead">{t("home.lead")}</p>
      <p>{t("home.body")}</p>
      <p className="note">{t("home.notice")}</p>
      {ready && (
        <Link className="button" href={loggedIn ? "/dashboard" : "/login"}>
          {loggedIn ? t("home.dashboard") : t("home.start")}
        </Link>
      )}
    </>
  );
}
