import { describe, expect, it } from "vitest";
import { documentProblem, formatSize } from "./files";

describe("formatSize", () => {
  it("shows KB below 1 MB and MB above", () => {
    expect(formatSize(500)).toBe("1 KB");
    expect(formatSize(2048)).toBe("2 KB");
    expect(formatSize(1.5 * 1024 * 1024)).toBe("1.5 MB");
  });
});

describe("documentProblem", () => {
  it("accepts PDF, JPEG and PNG within the limit", () => {
    for (const type of ["application/pdf", "image/jpeg", "image/png"]) {
      expect(documentProblem({ size: 1000, type }, 15)).toBeNull();
    }
  });
  it("rejects other types", () => {
    expect(documentProblem({ size: 1000, type: "video/mp4" }, 15)).toBe("type");
    expect(documentProblem({ size: 1000, type: "text/html" }, 15)).toBe("type");
  });
  it("rejects files over the limit", () => {
    expect(documentProblem({ size: 16 * 1024 * 1024, type: "application/pdf" }, 15)).toBe("size");
  });
  it("leaves an unknown type to the server", () => {
    expect(documentProblem({ size: 1000, type: "" }, 15)).toBeNull();
  });
});
