import { describe, expect, it } from "vitest";
import { MESSAGES } from "./messages";
import { assistedMessageKey, missingMessageKey } from "./review";

describe("review messages", () => {
  it("has text in both languages for every reason the server can give", () => {
    for (const reason of ["connection", "category", "title", "description", "evidence"]) {
      const key = missingMessageKey(reason);
      expect(key, reason).not.toBe("review.missing.other");
      expect(MESSAGES.en[key].trim()).not.toBe("");
      expect(MESSAGES.hi[key].trim()).not.toBe("");
    }
  });

  it("falls back to a general message for an unknown reason", () => {
    expect(missingMessageKey("something_new")).toBe("review.missing.other");
    expect(missingMessageKey("constructor")).toBe("review.missing.other");
  });

  it("maps every assisted-alternative status", () => {
    expect(assistedMessageKey("pending_review")).toBe("review.assisted.pending_review");
    expect(assistedMessageKey("approved")).toBe("review.assisted.approved");
    expect(assistedMessageKey("rejected")).toBe("review.assisted.rejected");
    expect(assistedMessageKey(null)).toBeNull();
    expect(assistedMessageKey("unknown")).toBeNull();
  });
});
