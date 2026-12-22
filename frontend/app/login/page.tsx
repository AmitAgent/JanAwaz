"use client";

import { useRouter } from "next/navigation";
import { useEffect, useState } from "react";
import { ErrorLine } from "@/components/Message";
import { requestCode, verifyCode } from "@/lib/api";
import { useAuth } from "@/lib/auth";
import { useI18n } from "@/lib/i18n";

type Kind = "mobile" | "email";

export default function LoginPage() {
  const { t, explain } = useI18n();
  const { ready, loggedIn, signIn } = useAuth();
  const router = useRouter();

  const [kind, setKind] = useState<Kind>("mobile");
  const [value, setValue] = useState("");
  const [code, setCode] = useState("");
  const [sentTo, setSentTo] = useState<string | null>(null);
  const [wait, setWait] = useState(0);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    if (ready && loggedIn) router.replace("/dashboard");
  }, [ready, loggedIn, router]);

  // Count down until a new code may be requested.
  useEffect(() => {
    if (wait <= 0) return;
    const timer = setTimeout(() => setWait((n) => n - 1), 1000);
    return () => clearTimeout(timer);
  }, [wait]);

  async function send(event?: React.FormEvent) {
    event?.preventDefault();
    setBusy(true);
    setError(null);
    try {
      const result = await requestCode(kind, value.trim());
      setSentTo(value.trim());
      setCode("");
      setWait(result.resend_after_seconds);
    } catch (e) {
      setError(explain(e, { 400: "err.emailOnly", 403: "err.notInvited", 422: "err.invalidContact" }));
    } finally {
      setBusy(false);
    }
  }

  async function verify(event: React.FormEvent) {
    event.preventDefault();
    setBusy(true);
    setError(null);
    try {
      const result = await verifyCode(kind, sentTo ?? value.trim(), code.trim());
      signIn(result.access_token);
      router.replace("/dashboard");
    } catch (e) {
      setError(explain(e, { 400: "err.invalidCode" }));
      setBusy(false);
    }
  }

  return (
    <>
      <h1>{t("login.title")}</h1>
      <p>{t("login.intro")}</p>

      {sentTo === null ? (
        <form onSubmit={send}>
          <fieldset>
            <legend>{t("login.kind")}</legend>
            <label className="choice">
              <input type="radio" name="kind" checked={kind === "mobile"} onChange={() => setKind("mobile")} />
              {t("login.kind.mobile")}
            </label>
            <label className="choice">
              <input type="radio" name="kind" checked={kind === "email"} onChange={() => setKind("email")} />
              {t("login.kind.email")}
            </label>
          </fieldset>
          <label htmlFor="contact">{t(kind === "mobile" ? "login.value.mobile" : "login.value.email")}</label>
          <input
            id="contact"
            required
            maxLength={320}
            value={value}
            onChange={(e) => setValue(e.target.value)}
            type={kind === "mobile" ? "tel" : "email"}
            inputMode={kind === "mobile" ? "tel" : "email"}
            autoComplete={kind === "mobile" ? "tel" : "email"}
          />
          <ErrorLine text={error} />
          <button type="submit" disabled={busy || !value.trim()}>
            {busy ? t("login.sending") : t("login.send")}
          </button>
        </form>
      ) : (
        <form onSubmit={verify}>
          <p role="status">{t("login.sent", { value: sentTo })}</p>
          <label htmlFor="code">{t("login.code")}</label>
          <input
            id="code"
            required
            value={code}
            onChange={(e) => setCode(e.target.value.replace(/\D/g, "").slice(0, 6))}
            inputMode="numeric"
            autoComplete="one-time-code"
            pattern="\d{6}"
            maxLength={6}
            className="code"
            autoFocus
          />
          <ErrorLine text={error} />
          <button type="submit" disabled={busy || code.length !== 6}>
            {busy ? t("login.verifying") : t("login.verify")}
          </button>
          <p className="muted">
            {wait > 0 ? (
              t("login.resendIn", { n: wait })
            ) : (
              <button type="button" className="link" disabled={busy} onClick={() => void send()}>
                {t("login.resend")}
              </button>
            )}
          </p>
          <button
            type="button"
            className="link"
            onClick={() => {
              setSentTo(null);
              setError(null);
            }}
          >
            {t("login.change")}
          </button>
        </form>
      )}
    </>
  );
}
