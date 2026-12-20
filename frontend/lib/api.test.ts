import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { ApiError, api, clearToken, getToken, setToken, setUnauthorizedHandler } from "./api";

function memoryStorage() {
  const data = new Map<string, string>();
  return {
    getItem: (k: string) => data.get(k) ?? null,
    setItem: (k: string, v: string) => void data.set(k, v),
    removeItem: (k: string) => void data.delete(k),
  };
}

function reply(status: number, body?: unknown, headers: Record<string, string> = {}) {
  return new Response(body === undefined ? null : JSON.stringify(body), { status, headers });
}

beforeEach(() => {
  vi.stubGlobal("localStorage", memoryStorage());
});
afterEach(() => {
  vi.unstubAllGlobals();
  setUnauthorizedHandler(null);
});

describe("token storage", () => {
  it("keeps and forgets the token", () => {
    expect(getToken()).toBeNull();
    setToken("abc");
    expect(getToken()).toBe("abc");
    clearToken();
    expect(getToken()).toBeNull();
  });

  it("survives blocked storage", () => {
    vi.stubGlobal("localStorage", {
      getItem: () => {
        throw new Error("blocked");
      },
      setItem: () => {
        throw new Error("blocked");
      },
      removeItem: () => {
        throw new Error("blocked");
      },
    });
    expect(getToken()).toBeNull();
    expect(() => setToken("x")).not.toThrow();
    expect(() => clearToken()).not.toThrow();
  });
});

describe("api", () => {
  it("sends the bearer token and a JSON body", async () => {
    setToken("tok");
    const fetchMock = vi.fn().mockResolvedValue(reply(200, { ok: true }));
    vi.stubGlobal("fetch", fetchMock);
    await api("/complaints", { method: "POST", body: { a: 1 } });
    const [, init] = fetchMock.mock.calls[0];
    expect(init.headers.Authorization).toBe("Bearer tok");
    expect(init.headers["Content-Type"]).toBe("application/json");
    expect(init.body).toBe('{"a":1}');
  });

  it("does not send the token on login calls", async () => {
    setToken("tok");
    const fetchMock = vi.fn().mockResolvedValue(reply(200, {}));
    vi.stubGlobal("fetch", fetchMock);
    await api("/auth/otp/request", { method: "POST", body: {}, auth: false });
    expect(fetchMock.mock.calls[0][1].headers.Authorization).toBeUndefined();
  });

  it("returns undefined for 204", async () => {
    vi.stubGlobal("fetch", vi.fn().mockResolvedValue(reply(204)));
    expect(await api("/auth/logout", { method: "POST" })).toBeUndefined();
  });

  it("turns server errors into ApiError with status, message and Retry-After", async () => {
    vi.stubGlobal("fetch", vi.fn().mockResolvedValue(reply(429, { detail: "slow down" }, { "Retry-After": "42" })));
    const error = await api("/x").catch((e) => e);
    expect(error).toBeInstanceOf(ApiError);
    expect(error).toMatchObject({ status: 429, message: "slow down", retryAfter: 42 });
  });

  it("reads the message from structured details", async () => {
    vi.stubGlobal("fetch", vi.fn().mockResolvedValue(reply(422, { detail: { message: "not ready", missing: ["title"] } })));
    expect(await api("/x").catch((e) => e)).toMatchObject({ status: 422, message: "not ready" });
  });

  it("copes with an error body that is not JSON", async () => {
    vi.stubGlobal("fetch", vi.fn().mockResolvedValue(new Response("<html>", { status: 500 })));
    expect(await api("/x").catch((e) => e)).toMatchObject({ status: 500 });
  });

  it("reports an unreachable server as status 0", async () => {
    vi.stubGlobal("fetch", vi.fn().mockRejectedValue(new TypeError("failed")));
    expect(await api("/x").catch((e) => e)).toMatchObject({ status: 0 });
  });

  it("calls the unauthorized handler on 401, but not for login calls", async () => {
    const handler = vi.fn();
    setUnauthorizedHandler(handler);
    vi.stubGlobal("fetch", vi.fn().mockResolvedValue(reply(401, { detail: "Not authenticated" })));
    await api("/complaints").catch(() => undefined);
    expect(handler).toHaveBeenCalledTimes(1);
    await api("/auth/otp/verify", { method: "POST", body: {}, auth: false }).catch(() => undefined);
    expect(handler).toHaveBeenCalledTimes(1);
  });
});

describe("file upload", () => {
  it("sends FormData without a JSON content type", async () => {
    const fetchMock = vi.fn().mockResolvedValue(reply(201, { id: "m1" }));
    vi.stubGlobal("fetch", fetchMock);
    const { uploadDocument } = await import("./api");
    const file = new File(["%PDF-1.4"], "bill.pdf", { type: "application/pdf" });
    await uploadDocument("c1", file);
    const [url, init] = fetchMock.mock.calls[0];
    expect(url).toContain("/complaints/c1/media");
    expect(init.body).toBeInstanceOf(FormData);
    expect((init.body as FormData).get("kind")).toBe("document");
    expect(init.headers["Content-Type"]).toBeUndefined();
  });
});
