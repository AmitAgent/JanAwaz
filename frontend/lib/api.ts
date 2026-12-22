/** The only place the frontend talks to the backend. */

export const API_URL = process.env.NEXT_PUBLIC_API_URL ?? "http://localhost:8000";

const TOKEN_KEY = "janawaz.token";

export type Discom = "SBPDCL" | "NBPDCL";
export type ComplaintStatus = "draft" | "approved" | "submitted";

export interface Complaint {
  id: string;
  connection_id: string | null;
  status: ComplaintStatus;
  category: string | null;
  title: string | null;
  description: string | null;
  created_at: string;
  approved_at: string | null;
}

export interface Connection {
  id: string;
  discom: Discom;
  ca_number_normalized: string;
}

export interface Suggestion {
  title: string;
  category: string;
  description: string;
  missing_details: string[];
}

export interface MediaItem {
  id: string;
  complaint_id: string;
  kind: "video" | "audio" | "document";
  content_type: string;
  size_bytes: number;
  created_at: string;
}

export interface EvidenceSummary {
  video_count: number;
  audio_count: number;
  document_count: number;
  assisted_alternative_status: string | null;
  evidence_requirement_met: boolean;
}

/** Server limits for documents (see backend settings). Shown to the citizen and checked before upload. */
export const MAX_DOCUMENT_MB = 15;
export const MAX_DOCUMENTS = 10;
/** Server limits for videos. The recorder keeps 5 minutes well under 60 MB. */
export const MAX_VIDEO_MB = 60;
export const MAX_VIDEOS = 3;

/** Length of the reason for an assisted alternative (see backend: 10 to 1000 characters). */
export const MIN_REASON = 10;
export const MAX_REASON = 1000;

export interface AssistedRequest {
  id: string;
  complaint_id: string;
  status: "pending_review" | "approved" | "rejected";
}

export interface Transcription {
  text: string;
  language: string | null;
  truncated: boolean;
  ai_generated: boolean;
}

export interface OtpRequested {
  expires_in_seconds: number;
  resend_after_seconds: number;
}

export interface TokenOut {
  access_token: string;
  expires_at: string;
  user_id: string;
}

export const CATEGORIES = [
  "no_power",
  "voltage_fluctuation",
  "billing",
  "meter",
  "transformer",
  "line_damage",
  "new_connection",
  "safety_hazard",
  "other",
] as const;

export class ApiError extends Error {
  /** HTTP status, or 0 when the server could not be reached. */
  status: number;
  /** Seconds from the Retry-After header, when there is one. */
  retryAfter: number | null;

  constructor(status: number, message: string, retryAfter: number | null = null) {
    super(message);
    this.name = "ApiError";
    this.status = status;
    this.retryAfter = retryAfter;
  }
}

// ---------- token storage ----------
// The login token lives in localStorage so a citizen is not logged out every time the tab closes.
// Pages therefore must never render untrusted HTML (React escapes text by default; we never use
// dangerouslySetInnerHTML).

export function getToken(): string | null {
  try {
    return globalThis.localStorage?.getItem(TOKEN_KEY) ?? null;
  } catch {
    return null;
  }
}

export function setToken(token: string): void {
  try {
    globalThis.localStorage?.setItem(TOKEN_KEY, token);
  } catch {
    /* storage blocked: the person stays logged in for this page only */
  }
}

export function clearToken(): void {
  try {
    globalThis.localStorage?.removeItem(TOKEN_KEY);
  } catch {
    /* nothing to clear */
  }
}

// ---------- requests ----------

let onUnauthorized: (() => void) | null = null;

/** Called when the server says the login is no longer valid. */
export function setUnauthorizedHandler(handler: (() => void) | null): void {
  onUnauthorized = handler;
}

interface Options {
  method?: "GET" | "POST" | "PATCH" | "DELETE";
  body?: unknown;
  /** false for the login calls, which have no token yet. */
  auth?: boolean;
  signal?: AbortSignal;
  /** Extra request headers, for example Idempotency-Key. */
  headers?: Record<string, string>;
}

function detailText(detail: unknown): string {
  if (typeof detail === "string") return detail;
  if (detail && typeof detail === "object" && "message" in detail) {
    return String((detail as { message: unknown }).message);
  }
  return "Request failed";
}

export async function api<T>(path: string, options: Options = {}): Promise<T> {
  const { method = "GET", body, auth = true, signal } = options;
  const headers: Record<string, string> = { ...(options.headers ?? {}) };
  // A file upload is sent as FormData: the browser sets its own Content-Type with the boundary.
  const isForm = typeof FormData !== "undefined" && body instanceof FormData;
  if (body !== undefined && !isForm) headers["Content-Type"] = "application/json";
  if (auth) {
    const token = getToken();
    if (token) headers.Authorization = `Bearer ${token}`;
  }

  let response: Response;
  try {
    response = await fetch(`${API_URL}${path}`, {
      method,
      headers,
      body: body === undefined ? undefined : isForm ? (body as FormData) : JSON.stringify(body),
      signal,
    });
  } catch (error) {
    if (error instanceof DOMException && error.name === "AbortError") throw error;
    throw new ApiError(0, "Could not reach the server");
  }

  if (response.ok) {
    return (response.status === 204 ? undefined : await response.json()) as T;
  }

  let message = "Request failed";
  try {
    message = detailText((await response.json()).detail);
  } catch {
    /* the body was not JSON */
  }
  const retry = Number(response.headers.get("Retry-After"));
  const error = new ApiError(response.status, message, Number.isFinite(retry) && retry > 0 ? retry : null);
  if (response.status === 401 && auth) onUnauthorized?.();
  throw error;
}

// ---------- endpoints ----------

export const requestCode = (kind: "mobile" | "email", value: string) =>
  api<OtpRequested>("/auth/otp/request", { method: "POST", body: { kind, value }, auth: false });

export const verifyCode = (kind: "mobile" | "email", value: string, code: string) =>
  api<TokenOut>("/auth/otp/verify", { method: "POST", body: { kind, value, code }, auth: false });

export const logoutRequest = () => api<void>("/auth/logout", { method: "POST" });

export const listConnections = () => api<Connection[]>("/connections");
export const linkConnection = (discom: Discom, ca_number: string) =>
  api<Connection>("/connections", { method: "POST", body: { discom, ca_number } });

export const listComplaints = () => api<Complaint[]>("/complaints");
export const getComplaint = (id: string) => api<Complaint>(`/complaints/${id}`);
export const createComplaint = (connection_id: string) =>
  api<Complaint>("/complaints", { method: "POST", body: { connection_id } });
export const updateComplaint = (
  id: string,
  changes: { category?: string | null; title?: string | null; description?: string | null },
) => api<Complaint>(`/complaints/${id}`, { method: "PATCH", body: changes });

export const suggestDraft = (id: string, text: string, language: string) =>
  api<{ suggestion: Suggestion }>(`/complaints/${id}/ai/draft`, {
    method: "POST",
    body: { text, language },
  });

export const getEvidence = (id: string) => api<EvidenceSummary>(`/complaints/${id}/evidence`);
export const listMedia = (id: string) => api<MediaItem[]>(`/complaints/${id}/media`);
export const uploadDocument = (id: string, file: File) => {
  const body = new FormData();
  body.append("kind", "document");
  body.append("file", file);
  return api<MediaItem>(`/complaints/${id}/media`, { method: "POST", body });
};
export const deleteMedia = (mediaId: string) => api<void>(`/media/${mediaId}`, { method: "DELETE" });

/**
 * Upload a recorded video with progress. fetch cannot report upload progress, so this one call uses
 * XMLHttpRequest. Errors are the same ApiError the other calls throw.
 */
export function uploadVideo(
  id: string,
  blob: Blob,
  filename: string,
  capturedAt: Date,
  onProgress: (fraction: number) => void,
  signal?: AbortSignal,
): Promise<MediaItem> {
  return new Promise((resolve, reject) => {
    const body = new FormData();
    body.append("kind", "video");
    body.append("client_captured_at", capturedAt.toISOString());
    body.append("file", blob, filename);

    const xhr = new XMLHttpRequest();
    xhr.open("POST", `${API_URL}/complaints/${id}/media`);
    const token = getToken();
    if (token) xhr.setRequestHeader("Authorization", `Bearer ${token}`);

    xhr.upload.onprogress = (event) => {
      if (event.lengthComputable && event.total > 0) onProgress(event.loaded / event.total);
    };
    xhr.onerror = () => reject(new ApiError(0, "Could not reach the server"));
    xhr.ontimeout = () => reject(new ApiError(0, "Could not reach the server"));
    xhr.onabort = () => reject(new DOMException("Aborted", "AbortError"));
    xhr.onload = () => {
      let parsed: unknown = null;
      try {
        parsed = JSON.parse(xhr.responseText);
      } catch {
        /* the body was not JSON */
      }
      if (xhr.status >= 200 && xhr.status < 300) {
        resolve(parsed as MediaItem);
        return;
      }
      const detail = parsed && typeof parsed === "object" ? (parsed as { detail?: unknown }).detail : undefined;
      const retry = Number(xhr.getResponseHeader("Retry-After"));
      const error = new ApiError(
        xhr.status,
        detail === undefined ? "Request failed" : detailText(detail),
        Number.isFinite(retry) && retry > 0 ? retry : null,
      );
      if (xhr.status === 401) onUnauthorized?.();
      reject(error);
    };
    signal?.addEventListener("abort", () => xhr.abort(), { once: true });
    xhr.send(body);
  });
}

export const requestAssisted = (id: string, reason: string) =>
  api<AssistedRequest>(`/complaints/${id}/evidence-exception`, { method: "POST", body: { reason } });

export const uploadAudio = (id: string, blob: Blob, filename: string) => {
  const body = new FormData();
  body.append("kind", "audio");
  body.append("file", blob, filename);
  return api<MediaItem>(`/complaints/${id}/media`, { method: "POST", body });
};

export const transcribeMedia = (mediaId: string, language: string) =>
  api<Transcription>(`/media/${mediaId}/ai/transcribe`, { method: "POST", body: { language } });

// ---------- review and approval ----------

export interface ReviewOut {
  complaint: Complaint;
  connection: { discom: Discom; ca_number: string } | null;
  media: { id: string; kind: "video" | "audio" | "document"; content_type: string; size_bytes: number }[];
  evidence: EvidenceSummary;
  ready: boolean;
  /** Machine-readable reasons: connection, category, title, description, evidence. */
  missing: string[];
  /** What the citizen approves. The server refuses the approval if the content changed since. */
  review_hash: string;
}

export const getReview = (id: string) => api<ReviewOut>(`/complaints/${id}/review`);
export const approveComplaint = (id: string, review_hash: string) =>
  api<Complaint>(`/complaints/${id}/approve`, { method: "POST", body: { review_hash, confirm: true } });
export const reopenComplaint = (id: string) => api<Complaint>(`/complaints/${id}/reopen`, { method: "POST" });

// ---------- sending ----------

export interface SendRecipient {
  id: string;
  name: string;
  email: string;
  official_source_url: string | null;
  verified_on: string;
}

export interface SendAttachment {
  kind: string;
  content_type: string;
  size_bytes: number;
  sha256: string;
  /** false when the file is too big to email: the email then lists its fingerprint only. */
  attached: boolean;
}

export interface SendPreview {
  complaint_status: string;
  recipient: SendRecipient | null;
  attachments: SendAttachment[];
  can_submit: boolean;
  /** Reasons sending is blocked. Shown as the server gives them. */
  blockers: string[];
  /** What the citizen confirms. The server refuses the send if anything changed since. */
  send_hash: string | null;
}

export interface SubmissionEvent {
  id: string;
  kind: string;
  source: string;
  official_reference: string | null;
  note: string | null;
  created_at: string;
}

export interface Submission {
  id: string;
  complaint_id: string;
  level: number;
  status: string;
  reference: string;
  recipient_name: string;
  recipient_email: string;
  recipient_source_url: string | null;
  recipient_verified_on: string | null;
  attachments: SendAttachment[];
  sent_at: string | null;
  error_code: string | null;
  created_at: string;
  acknowledged: boolean;
  delivery_problem: boolean;
  events: SubmissionEvent[];
}

export const getSendPreview = (id: string) => api<SendPreview>(`/complaints/${id}/submission-preview`);
export const listSubmissions = (id: string) => api<Submission[]>(`/complaints/${id}/submissions`);
/** Sends the approved complaint once. The same idempotency key never sends twice. */
export const sendComplaint = (id: string, send_hash: string, idempotencyKey: string) =>
  api<Submission>(`/complaints/${id}/submissions`, {
    method: "POST",
    body: { send_hash, confirm: true },
    headers: { "Idempotency-Key": idempotencyKey },
  });

// ---------- replies, reminders, escalation ----------

export const reportReply = (
  id: string,
  body: { kind: "official_acknowledged" | "official_reply"; official_reference: string | null; note: string | null },
) => api<SubmissionEvent>(`/complaints/${id}/acknowledgements`, { method: "POST", body });

export interface Reminder {
  id: string;
  complaint_id: string;
  reference: string;
  authority_name: string;
  response_days: number;
  due_at: string;
  rule_source_url: string | null;
}

export const listReminders = (complaintId?: string) =>
  api<Reminder[]>(complaintId ? `/complaints/${complaintId}/reminders` : "/reminders");

export interface Eligibility {
  can_escalate: boolean;
  blockers: string[];
  due_at: string | null;
  next_authority_name: string | null;
  existing_escalation_id: string | null;
}

export interface Escalation {
  id: string;
  level: number;
  status: ComplaintStatus;
  note: string | null;
  facts: {
    previous_reference: string;
    previous_sent_at: string;
    previous_authority_name: string;
    previous_response_days: number;
    previous_due_at: string;
    previous_source_url: string | null;
    next_authority_name: string;
  } | null;
  review_hash: string | null;
  blockers: string[];
}

export const MAX_NOTE = 1000;

export const getEligibility = (id: string) => api<Eligibility>(`/complaints/${id}/escalation-eligibility`);
export const listEscalations = (id: string) => api<Escalation[]>(`/complaints/${id}/escalations`);
export const createEscalation = (complaintId: string) =>
  api<Escalation>(`/complaints/${complaintId}/escalations`, { method: "POST", body: {} });
export const updateEscalationNote = (id: string, note: string | null) =>
  api<Escalation>(`/escalations/${id}`, { method: "PATCH", body: { note } });
export const approveEscalation = (id: string, review_hash: string) =>
  api<Escalation>(`/escalations/${id}/approve`, {
    method: "POST",
    body: { review_hash, confirm: true, no_reply_confirmed: true },
  });
export const reopenEscalation = (id: string) => api<Escalation>(`/escalations/${id}/reopen`, { method: "POST" });
export const getEscalationPreview = (id: string) =>
  api<Pick<SendPreview, "recipient" | "attachments" | "can_submit" | "blockers" | "send_hash">>(
    `/escalations/${id}/submission-preview`,
  );
export const sendEscalation = (id: string, send_hash: string, idempotencyKey: string) =>
  api<Submission>(`/escalations/${id}/submissions`, {
    method: "POST",
    body: { send_hash, confirm: true },
    headers: { "Idempotency-Key": idempotencyKey },
  });
