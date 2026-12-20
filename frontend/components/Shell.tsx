"use client";

import Link from "next/link";
import { useAuth } from "@/lib/auth";
import { useI18n } from "@/lib/i18n";

export function Shell({ children }: { children: React.ReactNode }) {
  const { language, setLanguage, t } = useI18n();
  const { ready, loggedIn, signOut } = useAuth();

  return (
    <>
      <a className="skip" href="#main">
        {t("nav.skip")}
      </a>
      <header className="bar">
        <Link href="/" className="brand">
          {t("app.name")}
        </Link>
        <nav aria-label="Main">
          {ready && loggedIn && <Link href="/dashboard">{t("nav.dashboard")}</Link>}
          {ready && loggedIn && (
            <button type="button" className="link" onClick={() => void signOut()}>
              {t("nav.logout")}
            </button>
          )}
          {ready && !loggedIn && <Link href="/login">{t("nav.login")}</Link>}
          <button
            type="button"
            className="link"
            lang={language === "en" ? "hi" : "en"}
            onClick={() => setLanguage(language === "en" ? "hi" : "en")}
          >
            {t("nav.language")}
          </button>
        </nav>
      </header>
      <main id="main" tabIndex={-1}>
        {children}
      </main>
    </>
  );
}
