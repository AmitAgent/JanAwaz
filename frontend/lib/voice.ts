/** Plain helpers for speaking instead of typing (no React or browser objects, so they are easy to test). */

/** The longest spoken note. Longer speech is cut by the server anyway, and long files fail on weak networks. */
export const MAX_VOICE_SECONDS = 120;

/** Shorter than this is treated as a mistake (an accidental tap). */
export const MIN_VOICE_SECONDS = 2;

/** Speech needs little: 32 kbps keeps two minutes under 0.5 MB. */
export const VOICE_BITS_PER_SECOND = 32_000;

const AUDIO_CANDIDATES = ["audio/webm;codecs=opus", "audio/webm", "audio/mp4", "audio/ogg;codecs=opus"] as const;

/** The first audio format this browser can record, or undefined to let the browser choose. */
export function pickAudioMimeType(isSupported: (type: string) => boolean): string | undefined {
  return AUDIO_CANDIDATES.find((type) => isSupported(type));
}

/** File ending for a recorded blob. The server checks the real contents anyway. */
export function audioExtension(type: string): string {
  if (type.startsWith("audio/mp4")) return "m4a";
  if (type.startsWith("audio/ogg")) return "ogg";
  return "webm";
}

/** Add spoken text after what the citizen already wrote, on a new line, never beyond `max` characters. */
export function appendText(existing: string, added: string, max: number): string {
  const extra = added.trim();
  if (!extra) return existing;
  const base = existing.trimEnd();
  const joined = base ? `${base}\n${extra}` : extra;
  return joined.length > max ? joined.slice(0, max) : joined;
}
