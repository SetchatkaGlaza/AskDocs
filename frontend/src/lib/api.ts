const TOKEN_KEY = "askdocs_token";

export const auth = {
  get: () => localStorage.getItem(TOKEN_KEY) || "",
  set: (t: string) => localStorage.setItem(TOKEN_KEY, t),
  clear: () => localStorage.removeItem(TOKEN_KEY),
};

export class ApiError extends Error {
  status: number;
  data: any;
  constructor(status: number, message: string, data?: any) {
    super(message);
    this.status = status;
    this.data = data;
  }
}

export async function api<T = any>(path: string, opts: RequestInit & { json?: any } = {}): Promise<T> {
  const headers: Record<string, string> = { ...(opts.headers as Record<string, string>) };
  if (opts.json !== undefined) headers["Content-Type"] = "application/json";
  const t = auth.get();
  if (t && path.startsWith("/api/admin")) headers["Authorization"] = `Bearer ${t}`;
  const r = await fetch(path, { ...opts, headers, body: opts.json !== undefined ? JSON.stringify(opts.json) : opts.body });
  if (r.status === 204) return undefined as T;
  const ct = r.headers.get("content-type") || "";
  const data = ct.includes("json") ? await r.json() : await r.text();
  if (!r.ok) {
    if (r.status === 401 && path.startsWith("/api/admin")) {
      auth.clear();
      if (!location.pathname.startsWith("/admin/login")) location.href = "/admin/login";
    }
    const d = (data as any)?.detail;
    const msg = typeof d === "string" ? d : d?.message || (typeof data === "string" ? data : "Ошибка запроса");
    throw new ApiError(r.status, msg, d ?? data);
  }
  return data as T;
}

export const withToken = (url: string) => `${url}${url.includes("?") ? "&" : "?"}token=${encodeURIComponent(auth.get())}`;
