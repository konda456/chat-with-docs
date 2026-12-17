// Typed client for the Django API (proxied at /api). Session cookie + CSRF header.

export type User = { id: number; email: string };

export type VersionStatus = "pending" | "processing" | "ready" | "failed";

export type DocVersion = {
  id: number;
  version_no: number;
  filename: string;
  file_type: string;
  file_size: number;
  status: VersionStatus;
  error: string;
  is_active: boolean;
  page_count: number | null;
  chunk_count: number;
  table_count: number;
  created_at: string;
  processed_at: string | null;
};

export type Doc = {
  id: number;
  title: string;
  source_url: string; // web documents only, else empty
  whole_site: boolean;
  created_at: string;
  updated_at: string;
  active_version: number | null;
  versions: DocVersion[];
};

export type Source = {
  id: number;
  number: number;
  score: number;
  document_id: number;
  document_title: string;
  version_id: number;
  version_no: number;
  filename: string;
  is_active: boolean;
  chunk_index: number;
  kind: "text" | "table";
  page_start: number | null;
  page_end: number | null;
  section: string;
  source_url: string; // web pages only, else empty
  content: string;
};

export type Message = {
  id: number;
  role: "user" | "assistant";
  content: string;
  grounded: boolean;
  redacted: boolean;
  created_at: string;
  citations: Source[];
};

export type Thread = { id: number; title: string; created_at: string; updated_at: string };

export class ApiError extends Error {
  constructor(
    message: string,
    public status: number,
  ) {
    super(message);
  }
}

function csrfToken(): string {
  const m = document.cookie.match(/(?:^|;\s*)csrftoken=([^;]+)/);
  return m ? decodeURIComponent(m[1]) : "";
}

let csrfReady: Promise<unknown> | null = null;
function ensureCsrf() {
  if (!csrfToken()) csrfReady ??= fetch("/api/auth/csrf", { credentials: "same-origin" });
  return csrfReady ?? Promise.resolve();
}

async function request<T>(method: string, path: string, body?: unknown): Promise<T> {
  const headers: Record<string, string> = {};
  let payload: BodyInit | undefined;
  if (method !== "GET") {
    await ensureCsrf();
    headers["X-CSRFToken"] = csrfToken();
  }
  if (body instanceof FormData) payload = body;
  else if (body !== undefined) {
    headers["Content-Type"] = "application/json";
    payload = JSON.stringify(body);
  }
  let res: Response;
  try {
    res = await fetch(`/api${path}`, { method, headers, body: payload, credentials: "same-origin" });
  } catch {
    throw new ApiError("Cannot reach the server. Is the backend running?", 0);
  }
  if (res.status === 204) return undefined as T;
  const data = await res.json().catch(() => ({}));
  if (!res.ok) {
    const msg = (data && (data.error || data.detail)) || `Request failed (${res.status})`;
    throw new ApiError(msg, res.status);
  }
  return data as T;
}

export const api = {
  me: () => request<User>("GET", "/auth/me"),
  login: (email: string, password: string) => request<User>("POST", "/auth/login", { email, password }),
  signup: (email: string, password: string) => request<User>("POST", "/auth/signup", { email, password }),
  logout: () => request<{ ok: boolean }>("POST", "/auth/logout"),

  documents: () => request<{ documents: Doc[] }>("GET", "/documents").then((r) => r.documents),
  upload: (file: File, documentId?: number) => {
    const fd = new FormData();
    fd.append("file", file);
    const path = documentId ? `/documents/${documentId}/versions` : "/documents";
    return request<{ document: Doc; version: DocVersion; is_new_version: boolean }>("POST", path, fd);
  },
  addUrl: (url: string, wholeSite: boolean) =>
    request<{ document: Doc; is_new: boolean }>("POST", "/documents/url", { url, whole_site: wholeSite }),
  refreshDocument: (id: number) => request<Doc>("POST", `/documents/${id}/refresh`),
  deleteDocument: (id: number) => request<void>("DELETE", `/documents/${id}`),
  deleteVersion: (id: number) => request<void>("DELETE", `/versions/${id}`),
  activateVersion: (id: number) => request<Doc>("POST", `/versions/${id}/activate`),
  chunk: (id: number) => request<Source>("GET", `/chunks/${id}`),

  threads: () => request<{ threads: Thread[] }>("GET", "/threads").then((r) => r.threads),
  createThread: () => request<Thread>("POST", "/threads"),
  thread: (id: number) => request<Thread & { messages: Message[] }>("GET", `/threads/${id}`),
  deleteThread: (id: number) => request<void>("DELETE", `/threads/${id}`),
  ask: (threadId: number, content: string, documentIds?: number[]) =>
    request<{ user_message: Message; assistant_message: Message }>("POST", `/threads/${threadId}/messages`, {
      content,
      document_ids: documentIds?.length ? documentIds : undefined,
    }),
};

export function pageLabel(s: { page_start: number | null; page_end: number | null }): string {
  if (!s.page_start) return "";
  return s.page_start === s.page_end || !s.page_end ? `p. ${s.page_start}` : `pp. ${s.page_start}–${s.page_end}`;
}

/** "example.com/rooms" for a web address. */
export function shortUrl(url: string): string {
  return url.replace(/^https?:\/\/(www\.)?/, "").replace(/\/$/, "");
}

export function formatBytes(n: number): string {
  if (n < 1024) return `${n} B`;
  if (n < 1024 * 1024) return `${(n / 1024).toFixed(0)} KB`;
  return `${(n / 1024 / 1024).toFixed(1)} MB`;
}
