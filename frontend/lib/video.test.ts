import { describe, expect, it } from "vitest";
import {
  DARK_LIMIT,
  MAX_VIDEO_SECONDS,
  averageBrightness,
  formatClock,
  isTooDark,
  pickVideoMimeType,
  videoExtension,
} from "./video";

describe("video helpers", () => {
  it("limits a recording to 5 minutes", () => {
    expect(MAX_VIDEO_SECONDS).toBe(300);
  });

  it("formats the clock", () => {
    expect(formatClock(0)).toBe("0:00");
    expect(formatClock(75)).toBe("1:15");
    expect(formatClock(300)).toBe("5:00");
    expect(formatClock(-3)).toBe("0:00");
    expect(formatClock(59.9)).toBe("0:59");
  });

  it("picks the first format the browser supports", () => {
    expect(pickVideoMimeType(() => true)).toBe("video/webm;codecs=vp9,opus");
    expect(pickVideoMimeType((t) => t === "video/mp4")).toBe("video/mp4");
    expect(pickVideoMimeType(() => false)).toBeUndefined();
  });

  it("names the file by format", () => {
    expect(videoExtension("video/mp4")).toBe("mp4");
    expect(videoExtension("video/mp4;codecs=avc1")).toBe("mp4");
    expect(videoExtension("video/webm")).toBe("webm");
  });

  it("measures brightness", () => {
    expect(averageBrightness([])).toBe(0);
    expect(averageBrightness([0, 0, 0, 255, 0, 0, 0, 255])).toBe(0);
    expect(Math.round(averageBrightness([255, 255, 255, 255]))).toBe(255);
    expect(averageBrightness([100, 100, 100, 255, 200, 200, 200, 255])).toBeCloseTo(150, 0);
  });

  it("calls a dark picture dark", () => {
    expect(isTooDark(DARK_LIMIT - 1)).toBe(true);
    expect(isTooDark(DARK_LIMIT)).toBe(false);
    expect(isTooDark(180)).toBe(false);
  });
});
