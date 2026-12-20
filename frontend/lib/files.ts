/** Small plain helpers for the evidence section (no React, so they are easy to test). */

export const DOCUMENT_TYPES = ["application/pdf", "image/jpeg", "image/png"] as const;

export function formatSize(bytes: number): string {
  if (bytes < 1024 * 1024) return `${Math.max(1, Math.round(bytes / 1024))} KB`;
  return `${(bytes / (1024 * 1024)).toFixed(1)} MB`;
}

/** Why a chosen file cannot be uploaded, or null when it looks fine. The server checks again. */
export function documentProblem(file: { size: number; type: string }, maxMb: number): "type" | "size" | null {
  // The browser's type is only a hint; the server looks at the real file contents.
  if (file.type && !(DOCUMENT_TYPES as readonly string[]).includes(file.type)) return "type";
  if (file.size > maxMb * 1024 * 1024) return "size";
  return null;
}
