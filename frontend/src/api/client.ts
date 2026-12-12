// Thin fetch wrapper: same-origin cookies, CSRF double-submit header, structured errors, idempotency keys.

export class ApiError extends Error {
  status: number
  code: string
  requestId?: string
  details?: unknown

  constructor(status: number, code: string, message: string, requestId?: string, details?: unknown) {
    super(message)
    this.status = status
    this.code = code
    this.requestId = requestId
    this.details = details
  }
}

const BASE = "/api/v1"

function csrfToken(): string | null {
  const m = document.cookie.split("; ").find((c) => c.startsWith("rasd_csrf="))
  return m ? decodeURIComponent(m.slice("rasd_csrf=".length)) : null
}

export function newIdempotencyKey(prefix = "ui"): string {
  const rnd = crypto.getRandomValues(new Uint8Array(12))
  return `${prefix}-${Array.from(rnd, (b) => b.toString(16).padStart(2, "0")).join("")}`
}

type Opts = { method?: string; body?: unknown; headers?: Record<string, string>; form?: FormData; raw?: boolean }

/** The GitHub Pages build answers API calls in the browser from recorded data (src/demo). In the
 *  normal build this constant is false and the demo code is removed from the bundle entirely. */
export const DEMO = import.meta.env.VITE_DEMO === "1"

export async function api<T = unknown>(path: string, opts: Opts = {}): Promise<T> {
  if (DEMO) {
    const { demoFetch } = await import("../demo/server")
    try {
      return (await demoFetch(path, opts)) as T
    } catch (e) {
      if (e instanceof ApiError && e.status === 401 && !path.startsWith("/auth/")) {
        window.dispatchEvent(new CustomEvent("rasd:unauthenticated", { detail: e.code }))
      }
      throw e
    }
  }
  const method = opts.method ?? (opts.body !== undefined || opts.form ? "POST" : "GET")
  const headers: Record<string, string> = { Accept: "application/json", ...(opts.headers ?? {}) }
  if (method !== "GET") {
    const t = csrfToken()
    if (t) headers["X-CSRF-Token"] = t
  }
  let body: BodyInit | undefined
  if (opts.form) body = opts.form
  else if (opts.body !== undefined) {
    headers["Content-Type"] = "application/json"
    body = JSON.stringify(opts.body)
  }
  let res: Response
  try {
    res = await fetch(BASE + path, { method, headers, body, credentials: "same-origin" })
  } catch {
    throw new ApiError(0, "network_error", "Network error")
  }
  if (opts.raw && res.ok) return res as unknown as T
  const text = await res.text()
  const data = text ? safeJson(text) : null
  if (!res.ok) {
    const e = (data as { error?: { code: string; message: string; request_id?: string; details?: unknown } })?.error
    const err = new ApiError(res.status, e?.code ?? "http_error", e?.message ?? res.statusText, e?.request_id ?? res.headers.get("X-Request-ID") ?? undefined, e?.details)
    if (res.status === 401 && !path.startsWith("/auth/")) window.dispatchEvent(new CustomEvent("rasd:unauthenticated", { detail: err.code }))
    throw err
  }
  return data as T
}

function safeJson(t: string): unknown {
  try {
    return JSON.parse(t)
  } catch {
    return t
  }
}

export async function download(path: string, body: unknown): Promise<void> {
  const res = await api<Response>(path, { method: "POST", body, raw: true })
  const blob = await res.blob()
  const cd = res.headers.get("Content-Disposition") ?? ""
  const m = /filename\*=UTF-8''([^;]+)/.exec(cd)
  const name = m ? decodeURIComponent(m[1]) : "download"
  const url = URL.createObjectURL(blob)
  const a = document.createElement("a")
  a.href = url
  a.download = name
  a.click()
  setTimeout(() => URL.revokeObjectURL(url), 2000)
}

export type Page<T> = { items: T[]; total: number; limit: number; next_cursor: string | null }

export function qs(params: Record<string, string | number | boolean | null | undefined>): string {
  const u = new URLSearchParams()
  for (const [k, v] of Object.entries(params)) if (v !== undefined && v !== null && v !== "") u.set(k, String(v))
  const s = u.toString()
  return s ? `?${s}` : ""
}
