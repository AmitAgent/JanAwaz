import { describe, expect, it } from "vitest";
import { blockerKeys } from "./escalation";

describe("blockerKeys", () => {
  it("maps known reasons and merges unknown ones", () => {
    expect(blockerKeys(["not_due", "x", "y"])).toEqual(["esc.block.not_due", "esc.block.other"]);
  });
});
