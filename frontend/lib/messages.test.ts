import { describe, expect, it } from "vitest";
import { MESSAGES } from "./messages";

const placeholders = (text: string) => [...text.matchAll(/\{(\w+)\}/g)].map((m) => m[1]).sort();

describe("messages", () => {
  const keys = Object.keys(MESSAGES.en);

  it("has the same keys in English and Hindi", () => {
    expect(Object.keys(MESSAGES.hi).sort()).toEqual([...keys].sort());
  });

  it("has no empty text", () => {
    for (const language of ["en", "hi"] as const) {
      for (const key of keys) {
        expect(MESSAGES[language][key as keyof typeof MESSAGES.en].trim(), `${language}:${key}`).not.toBe("");
      }
    }
  });

  it("fills the same {values} in both languages", () => {
    for (const key of keys) {
      const k = key as keyof typeof MESSAGES.en;
      expect(placeholders(MESSAGES.hi[k]), key).toEqual(placeholders(MESSAGES.en[k]));
    }
  });

  it("has a label for every complaint category the server knows", async () => {
    const { CATEGORIES } = await import("./api");
    for (const c of CATEGORIES) expect(MESSAGES.en).toHaveProperty(`category.${c}`);
  });
});
