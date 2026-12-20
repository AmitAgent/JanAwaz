"use client";

import { createContext, useCallback, useContext, useEffect, useMemo, useState } from "react";
import { ApiError } from "./api";
import { MESSAGES, type Language, type MessageKey } from "./messages";

const LANGUAGE_KEY = "janawaz.language";

type Vars = Record<string, string | number>;

export function translate(language: Language, key: MessageKey, vars?: Vars): string {
  const template = MESSAGES[language][key] ?? MESSAGES.en[key];
  if (!vars) return template;
  return template.replace(/\{(\w+)\}/g, (whole, name: string) =>
    name in vars ? String(vars[name]) : whole,
  );
}

/** The sentence to show for a failed request. `on` names a more specific message for a status. */
export function errorKey(error: unknown, on: Partial<Record<number, MessageKey>> = {}): {
  key: MessageKey;
  vars?: Vars;
} {
  if (!(error instanceof ApiError)) return { key: "err.generic" };
  const specific = on[error.status];
  if (specific) return { key: specific };
  switch (error.status) {
    case 0:
      return { key: "err.network" };
    case 401:
      return { key: "err.session" };
    case 413:
      return { key: "err.tooLong" };
    case 429:
      return error.retryAfter !== null && error.retryAfter <= 300
        ? { key: "err.tooMany", vars: { n: error.retryAfter } }
        : { key: "err.tooManyLater" };
    case 502:
    case 503:
      return { key: "err.unavailable" };
    default:
      return { key: "err.generic" };
  }
}

interface I18n {
  language: Language;
  setLanguage: (language: Language) => void;
  t: (key: MessageKey, vars?: Vars) => string;
  /** Turn a failed request into a sentence in the current language. */
  explain: (error: unknown, on?: Partial<Record<number, MessageKey>>) => string;
}

const Context = createContext<I18n | null>(null);

export function I18nProvider({ children }: { children: React.ReactNode }) {
  const [language, setLanguageState] = useState<Language>("en");

  // Read the saved choice after the first render so server and browser markup match.
  useEffect(() => {
    let saved: string | null = null;
    try {
      saved = localStorage.getItem(LANGUAGE_KEY);
    } catch {
      /* storage blocked */
    }
    if (saved === "hi" || saved === "en") setLanguageState(saved);
    else if (navigator.language?.toLowerCase().startsWith("hi")) setLanguageState("hi");
  }, []);

  useEffect(() => {
    document.documentElement.lang = language;
  }, [language]);

  const setLanguage = useCallback((next: Language) => {
    setLanguageState(next);
    try {
      localStorage.setItem(LANGUAGE_KEY, next);
    } catch {
      /* storage blocked */
    }
  }, []);

  const value = useMemo<I18n>(() => {
    const t = (key: MessageKey, vars?: Vars) => translate(language, key, vars);
    return {
      language,
      setLanguage,
      t,
      explain: (error, on) => {
        const { key, vars } = errorKey(error, on);
        return t(key, vars);
      },
    };
  }, [language, setLanguage]);

  return <Context.Provider value={value}>{children}</Context.Provider>;
}

export function useI18n(): I18n {
  const value = useContext(Context);
  if (!value) throw new Error("useI18n must be used inside I18nProvider");
  return value;
}
