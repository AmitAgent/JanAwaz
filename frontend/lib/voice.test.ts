import { describe, expect, it } from "vitest";
import { MAX_VOICE_SECONDS, appendText, audioExtension, pickAudioMimeType } from "./voice";

describe("voice helpers", () => {
  it("limits a spoken note to two minutes", () => {
    expect(MAX_VOICE_SECONDS).toBe(120);
  });

  it("picks the first audio format the browser can record", () => {
    expect(pickAudioMimeType(() => true)).toBe("audio/webm;codecs=opus");
    expect(pickAudioMimeType((t) => t === "audio/mp4")).toBe("audio/mp4");
    expect(pickAudioMimeType(() => false)).toBeUndefined();
  });

  it("names the file by format", () => {
    expect(audioExtension("audio/mp4")).toBe("m4a");
    expect(audioExtension("audio/mp4;codecs=mp4a.40.2")).toBe("m4a");
    expect(audioExtension("audio/ogg;codecs=opus")).toBe("ogg");
    expect(audioExtension("audio/webm;codecs=opus")).toBe("webm");
  });

  it("adds spoken text on a new line", () => {
    expect(appendText("", "no power", 100)).toBe("no power");
    expect(appendText("Light is out.  \n", "  since Monday ", 100)).toBe("Light is out.\nsince Monday");
    expect(appendText("kept", "   ", 100)).toBe("kept");
  });

  it("never goes over the box limit", () => {
    expect(appendText("a".repeat(8), "b".repeat(10), 12)).toHaveLength(12);
    expect(appendText("", "c".repeat(50), 20)).toHaveLength(20);
  });
});
