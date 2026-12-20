import type { MessageKey } from "./messages";

/** The reasons the server gives for "not ready to approve", mapped to citizen-facing text. */
const MISSING = new Map<string, MessageKey>([
  ["connection", "review.missing.connection"],
  ["category", "review.missing.category"],
  ["title", "review.missing.title"],
  ["description", "review.missing.description"],
  ["evidence", "review.missing.evidence"],
]);

export function missingMessageKey(reason: string): MessageKey {
  return MISSING.get(reason) ?? "review.missing.other";
}

const ASSISTED = new Map<string, MessageKey>([
  ["pending_review", "review.assisted.pending_review"],
  ["approved", "review.assisted.approved"],
  ["rejected", "review.assisted.rejected"],
]);

export function assistedMessageKey(status: string | null): MessageKey | null {
  return status ? (ASSISTED.get(status) ?? null) : null;
}
