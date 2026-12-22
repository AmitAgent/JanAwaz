import type { MessageKey } from "./messages";

const BLOCKERS = ["no_verified_rule", "no_next_authority", "not_due", "reply_recorded", "no_verified_recipient"];

/** Sentences for the server's reasons. Unknown reasons share one general sentence. */
export function blockerKeys(blockers: string[]): MessageKey[] {
  const keys = blockers.map((b) => `esc.block.${BLOCKERS.includes(b) ? b : "other"}` as MessageKey);
  return [...new Set(keys)];
}
