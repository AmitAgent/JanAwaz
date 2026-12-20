import { describe, expect, it } from "vitest";
import {
  DARK_LIMIT,
  reasonProblem,
  FLAT_LIMIT,
  brightnessSpread,
  isFlat,
  MIN_FACE_SECONDS,
  MIN_VOICE_SECONDS,
  VOICE_LEVEL,
  audioLevel,
  isSpeech,
  recordingProblem,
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

  it("measures sound level from analyser bytes", () => {
    expect(audioLevel([])).toBe(0);
    expect(audioLevel([128, 128, 128, 128])).toBe(0);
    expect(audioLevel([0, 255, 0, 255])).toBeGreaterThan(0.9);
    expect(isSpeech(VOICE_LEVEL)).toBe(true);
    expect(isSpeech(VOICE_LEVEL / 2)).toBe(false);
  });

  it("refuses a recording without enough face or voice", () => {
    expect(recordingProblem(MIN_FACE_SECONDS, MIN_VOICE_SECONDS)).toBeNull();
    expect(recordingProblem(MIN_FACE_SECONDS - 1, MIN_VOICE_SECONDS)).toBe("face");
    expect(recordingProblem(MIN_FACE_SECONDS, MIN_VOICE_SECONDS - 1)).toBe("voice");
    expect(recordingProblem(0, 0)).toBe("both");
  });

  it("does not punish what the browser could not measure", () => {
    expect(recordingProblem(null, null)).toBeNull();
    expect(recordingProblem(null, 0)).toBe("voice");
    expect(recordingProblem(0, null)).toBe("face");
  });

  it("sees a covered lens as a flat picture", () => {
    const flat = new Array(4 * 50).fill(180);
    expect(brightnessSpread(flat)).toBe(0);
    expect(isFlat(brightnessSpread(flat))).toBe(true);
    const busy = [];
    for (let i = 0; i < 50; i++) busy.push(i % 2 ? 40 : 220, 100, 100, 255);
    expect(brightnessSpread(busy)).toBeGreaterThan(FLAT_LIMIT);
  });

  it("checks the written reason", () => {
    expect(reasonProblem("", 10, 1000)).toBe("short");
    expect(reasonProblem("   too short  ", 10, 1000)).toBe("short");
    expect(reasonProblem("My home is dark at night", 10, 1000)).toBeNull();
    expect(reasonProblem("x".repeat(1001), 10, 1000)).toBe("long");
  });
});
