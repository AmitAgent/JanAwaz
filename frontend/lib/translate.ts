/** Plain functions behind the i18n provider: no React here, so they are easy to test. */

import { ApiError } from "./api";
import { MESSAGES, type Language, type MessageKey } from "./messages";

export type Vars = Record<string, string | number>;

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
