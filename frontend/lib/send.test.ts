import { describe, expect, it } from "vitest";
import { MESSAGES } from "./messages";
import {
  attachmentKindKey,
  blockerMessageKey,
  eventMessageKey,
  newIdempotencyKey,
  safeUrl,
  statusMessageKey,
} from "./send";

describe("send messages", () => {
  it("has text in both languages for the known statuses, events and file kinds", () => {
    const keys = [
      ...["pending", "sent", "failed"].map((s) => statusMessageKey(s)),
      ...["official_acknowledged", "official_reply", "unknown"].map((k) => eventMessageKey(k)),
      ...["video", "audio", "document", "unknown"].map((k) => attachmentKindKey(k)),
    ];
    for (const key of keys) {
      expect(key).not.toBeNull();
      expect(MESSAGES.en[key!].trim()).not.toBe("");
      expect(MESSAGES.hi[key!].trim()).not.toBe("");
    }
  });

  it("returns no text for an unknown status, so the screen can show it as it is", () => {
    expect(statusMessageKey("something_new")).toBeNull();
    expect(statusMessageKey("constructor")).toBeNull();
  });

  it("falls back for unknown events and file kinds", () => {
    expect(eventMessageKey("constructor")).toBe("send.event.other");
    expect(attachmentKindKey("constructor")).toBe("send.kind.other");
  });
});

describe("safeUrl", () => {
  it("allows http and https links", () => {
    expect(safeUrl("https://example.org/page")).toBe("https://example.org/page");
    expect(safeUrl("http://example.org/")).toBe("http://example.org/");
  });

  it("rejects other schemes, bad text and nothing", () => {
    expect(safeUrl("javascript:alert(1)")).toBeNull();
    expect(safeUrl("data:text/html,x")).toBeNull();
    expect(safeUrl("not a url")).toBeNull();
    expect(safeUrl(null)).toBeNull();
  });
});

describe("newIdempotencyKey", () => {
  it("makes a different safe key each time", () => {
    const a = newIdempotencyKey();
    const b = newIdempotencyKey();
    expect(a).not.toBe(b);
    expect(a).toMatch(/^[A-Za-z0-9-]{16,64}$/);
  });
});

describe("blockerMessageKey", () => {
  it("has text in both languages for every reason the server gives", () => {
    const codes = [
      "already_submitted",
      "not_approved",
      "approval_outdated",
      "no_verified_recipient",
      "submission_in_progress",
      "connection",
      "category",
      "title",
      "description",
      "evidence",
    ];
    for (const code of codes) {
      const key = blockerMessageKey(code);
      expect(key, code).not.toBeNull();
      expect(MESSAGES.en[key!].trim()).not.toBe("");
      expect(MESSAGES.hi[key!].trim()).not.toBe("");
    }
  });

  it("returns nothing for an unknown reason", () => {
    expect(blockerMessageKey("something_new")).toBeNull();
    expect(blockerMessageKey("constructor")).toBeNull();
  });
});
