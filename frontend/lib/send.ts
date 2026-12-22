import type { MessageKey } from "./messages";

const STATUS = new Map<string, MessageKey>([
  ["pending", "send.status.pending"],
  ["sent", "send.status.sent"],
  ["failed", "send.status.failed"],
]);

/** Text for a submission status, or null for a status this screen does not know. */
export function statusMessageKey(status: string): MessageKey | null {
  return STATUS.get(status) ?? null;
}

const EVENTS = new Map<string, MessageKey>([
  ["official_acknowledged", "send.event.official_acknowledged"],
  ["official_reply", "send.event.official_reply"],
]);

export function eventMessageKey(kind: string): MessageKey {
  return EVENTS.get(kind) ?? "send.event.other";
}

const KINDS = new Map<string, MessageKey>([
  ["video", "send.kind.video"],
  ["audio", "send.kind.audio"],
  ["document", "send.kind.document"],
]);

export function attachmentKindKey(kind: string): MessageKey {
  return KINDS.get(kind) ?? "send.kind.other";
}

/** Only http(s) links from the server are shown as links. */
export function safeUrl(url: string | null): string | null {
  if (!url) return null;
  try {
    const parsed = new URL(url);
    return parsed.protocol === "https:" || parsed.protocol === "http:" ? parsed.toString() : null;
  } catch {
    return null;
  }
}

/** A fresh Idempotency-Key. Works on plain http too, where crypto.randomUUID does not exist. */
export function newIdempotencyKey(): string {
  const c = globalThis.crypto;
  if (c?.randomUUID) return c.randomUUID();
  const bytes = new Uint8Array(16);
  if (c?.getRandomValues) c.getRandomValues(bytes);
  else for (let i = 0; i < bytes.length; i++) bytes[i] = Math.floor(Math.random() * 256);
  return Array.from(bytes, (b) => b.toString(16).padStart(2, "0")).join("");
}

const BLOCKERS = new Map<string, MessageKey>([
  ["already_submitted", "send.blocker.already_submitted"],
  ["not_approved", "send.blocker.not_approved"],
  ["approval_outdated", "send.blocker.approval_outdated"],
  ["no_verified_recipient", "send.blocker.no_verified_recipient"],
  ["submission_in_progress", "send.blocker.submission_in_progress"],
  // the items a complaint can still be missing (same reasons as the review screen)
  ["connection", "review.missing.connection"],
  ["category", "review.missing.category"],
  ["title", "review.missing.title"],
  ["description", "review.missing.description"],
  ["evidence", "review.missing.evidence"],
]);

/** Text for a reason sending is blocked, or null for a reason this screen does not know. */
export function blockerMessageKey(code: string): MessageKey | null {
  return BLOCKERS.get(code) ?? null;
}
