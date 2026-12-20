"use client";

import { createContext, useCallback, useContext, useEffect, useMemo, useState } from "react";
import type { Language, MessageKey } from "./messages";
import { type Vars, errorKey, translate } from "./translate";

const LANGUAGE_KEY = "janawaz.language";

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
