/** Plain helpers for the video recorder (no React or browser objects, so they are easy to test). */

/** The longest recording allowed. The recorder stops by itself here. */
export const MAX_VIDEO_SECONDS = 5 * 60;

/** Low quality on purpose: phones record very large files by default. 5 minutes is about 40 MB. */
export const VIDEO_BITS_PER_SECOND = 1_000_000;
export const AUDIO_BITS_PER_SECOND = 64_000;

/** Below this average brightness (0 to 255) the picture is too dark to show a face. */
export const DARK_LIMIT = 55;

const MIME_CANDIDATES = [
  "video/webm;codecs=vp9,opus",
  "video/webm;codecs=vp8,opus",
  "video/webm",
  "video/mp4",
] as const;

/** The first recording format this browser can make, or undefined to let the browser choose. */
export function pickVideoMimeType(isSupported: (type: string) => boolean): string | undefined {
  return MIME_CANDIDATES.find((type) => isSupported(type));
}

/** File ending for a recorded blob. The server checks the real contents anyway. */
export function videoExtension(type: string): string {
  return type.startsWith("video/mp4") ? "mp4" : "webm";
}

/** 75 seconds becomes "1:15". */
export function formatClock(totalSeconds: number): string {
  const s = Math.max(0, Math.floor(totalSeconds));
  return `${Math.floor(s / 60)}:${String(s % 60).padStart(2, "0")}`;
}

/** Average brightness (0 to 255) of RGBA pixel data. An empty picture counts as dark. */
export function averageBrightness(rgba: ArrayLike<number>): number {
  const pixels = Math.floor(rgba.length / 4);
  if (pixels === 0) return 0;
  let total = 0;
  for (let i = 0; i < pixels; i++) {
    const o = i * 4;
    total += 0.2126 * rgba[o] + 0.7152 * rgba[o + 1] + 0.0722 * rgba[o + 2];
  }
  return total / pixels;
}

export const isTooDark = (average: number): boolean => average < DARK_LIMIT;

/** A lens covered by a hand or cloth gives an almost single-colour picture, even in a bright room. */
export const FLAT_LIMIT = 10;

/** How much the brightness varies across the picture (standard deviation of brightness). */
export function brightnessSpread(rgba: ArrayLike<number>): number {
  const pixels = Math.floor(rgba.length / 4);
  if (pixels === 0) return 0;
  let sum = 0;
  let sumSquares = 0;
  for (let i = 0; i < pixels; i++) {
    const o = i * 4;
    const y = 0.2126 * rgba[o] + 0.7152 * rgba[o + 1] + 0.0722 * rgba[o + 2];
    sum += y;
    sumSquares += y * y;
  }
  const mean = sum / pixels;
  return Math.sqrt(Math.max(0, sumSquares / pixels - mean * mean));
}

export const isFlat = (spread: number): boolean => spread < FLAT_LIMIT;

/** The video is refused unless the face was clearly visible this many seconds in total. */
export const MIN_FACE_SECONDS = 15;
/** ...and the person was heard speaking this many seconds in total. */
export const MIN_VOICE_SECONDS = 10;

/** Sound level (0 to 1) above which we count the moment as speech. Quiet room noise stays below. */
export const VOICE_LEVEL = 0.03;

/** Loudness of one audio sample block. Bytes from an AnalyserNode are centred on 128. */
export function audioLevel(bytes: ArrayLike<number>): number {
  if (bytes.length === 0) return 0;
  let sum = 0;
  for (let i = 0; i < bytes.length; i++) {
    const v = (bytes[i] - 128) / 128;
    sum += v * v;
  }
  return Math.sqrt(sum / bytes.length);
}

export const isSpeech = (level: number): boolean => level >= VOICE_LEVEL;

/**
 * What is missing from a recording. A null measurement means this browser could not measure it
 * (for example no audio analyser), and that is never held against the citizen.
 */
export function recordingProblem(
  faceSeconds: number | null,
  voiceSeconds: number | null,
): "face" | "voice" | "both" | null {
  const face = faceSeconds !== null && faceSeconds < MIN_FACE_SECONDS;
  const voice = voiceSeconds !== null && voiceSeconds < MIN_VOICE_SECONDS;
  if (face && voice) return "both";
  if (face) return "face";
  if (voice) return "voice";
  return null;
}

/** Why a written reason cannot be sent yet, or null when it is fine. The server checks again. */
export function reasonProblem(reason: string, min: number, max: number): "short" | "long" | null {
  const length = reason.trim().length;
  if (length < min) return "short";
  if (length > max) return "long";
  return null;
}
