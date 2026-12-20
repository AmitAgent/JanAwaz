import { describe, expect, it } from "vitest";
import { ApiError } from "./api";
import { errorKey, translate } from "./translate";

describe("translate", () => {
  it("fills values in both languages", () => {
    expect(translate("en", "login.resendIn", { n: 30 })).toContain("30");
    expect(translate("hi", "login.resendIn", { n: 30 })).toContain("30");
  });

  it("leaves an unknown {value} visible instead of hiding it", () => {
    expect(translate("en", "login.sent", {})).toContain("{value}");
  });

  it("shows text with no values untouched", () => {
    expect(translate("en", "nav.logout")).toBe("Log out");
  });
});

describe("errorKey", () => {
  const e = (status: number, retry: number | null = null) => new ApiError(status, "x", retry);

  it("maps common statuses", () => {
    expect(errorKey(e(0)).key).toBe("err.network");
    expect(errorKey(e(401)).key).toBe("err.session");
    expect(errorKey(e(413)).key).toBe("err.tooLong");
    expect(errorKey(e(503)).key).toBe("err.unavailable");
    expect(errorKey(e(500)).key).toBe("err.generic");
    expect(errorKey(new Error("boom")).key).toBe("err.generic");
  });

  it("uses a page's own message for a status", () => {
    expect(errorKey(e(422), { 422: "err.invalidCa" }).key).toBe("err.invalidCa");
    expect(errorKey(e(400), { 400: "err.invalidCode" }).key).toBe("err.invalidCode");
  });

  it("tells the wait for short limits and says 'later' for long ones", () => {
    expect(errorKey(e(429, 40))).toEqual({ key: "err.tooMany", vars: { n: 40 } });
    expect(errorKey(e(429, 3600)).key).toBe("err.tooManyLater");
    expect(errorKey(e(429)).key).toBe("err.tooManyLater");
  });
});
