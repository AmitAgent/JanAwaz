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
