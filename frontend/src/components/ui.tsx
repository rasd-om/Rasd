import { useEffect, useId, useRef, useState, type ReactNode } from "react"
import { ApiError } from "../api/client"
import { useI18n } from "../i18n"
import { en } from "../i18n/dict"
import { Icon } from "./Icon"

// ------------------------------------------------------------------ chips (icon + text, never colour alone)

const PRIORITY: Record<string, { tone: string; icon: string }> = {
  urgent: { tone: "critical", icon: "alert" },
  priority_review: { tone: "critical", icon: "flag" },
  routine_review: { tone: "warning", icon: "eye" },
  verification_needed: { tone: "info", icon: "id" },
  monitor: { tone: "muted", icon: "minus" },
}
const ROUTE: Record<string, { tone: string; icon: string }> = {
  human_review: { tone: "critical", icon: "eye" },
  verification_needed: { tone: "info", icon: "id" },
  monitor: { tone: "muted", icon: "minus" },
}

export function PriorityChip({ value }: { value?: string | null }) {
  const { t } = useI18n()
  const v = value ?? "unscored"
  const m = PRIORITY[v] ?? { tone: "muted", icon: "minus" }
  return <span className={`chip ${m.tone}`}><Icon name={m.icon} />{t(`priority.${v}`)}</span>
}

export function RouteChip({ value }: { value?: string | null }) {
  const { t } = useI18n()
  if (!value) return <span className="chip muted">—</span>
  const m = ROUTE[value] ?? { tone: "muted", icon: "minus" }
  return <span className={`chip ${m.tone}`}><Icon name={m.icon} />{t(`route.${value}`)}</span>
}

const STATUS_TONE: Record<string, [string, string]> = {
  closed: ["muted", "check"], resolved: ["ok", "check"], accepted: ["ok", "check"], approved: ["ok", "check"], active: ["ok", "check"],
  verified: ["ok", "checkCircle"], committed: ["ok", "check"], succeeded: ["ok", "check"], completed: ["ok", "check"],
  rejected: ["critical", "x"], failed: ["critical", "x"], dead: ["critical", "x"], denied: ["critical", "x"],
  awaiting_verification: ["info", "clock"], pending: ["info", "clock"], pending_approval: ["warning", "clock"], submitted: ["info", "inbox"],
  manager_review: ["warning", "gavel"], committee_review: ["warning", "gavel"], under_review: ["accent", "eye"], reanalysis: ["info", "refresh"],
  new: ["accent", "star"], open: ["accent", "star"], proposed: ["warning", "clock"], queued: ["info", "clock"], running: ["info", "refresh"],
  unverified: ["warning", "alert"], partially_verified: ["warning", "alert"], draft: ["muted", "file"], dismissed: ["muted", "minus"],
  degraded: ["warning", "alert"], abstained: ["muted", "pause"], ok: ["ok", "check"],
}

export function StatusChip({ value, prefix = "status" }: { value?: string | null; prefix?: string }) {
  const { t } = useI18n()
  if (!value) return <span className="chip muted">—</span>
  const [tone, icon] = STATUS_TONE[value] ?? ["muted", "info"]
  return <span className={`chip ${tone}`}><Icon name={icon} />{t(`${prefix}.${value}`)}</span>
}

export function Chip({ tone = "", icon, children }: { tone?: string; icon?: string; children: ReactNode }) {
  return <span className={`chip ${tone}`}>{icon && <Icon name={icon} />}{children}</span>
}

export function SeverityChip({ value }: { value: string }) {
  const { t } = useI18n()
  const tone = value === "high" ? "critical" : value === "medium" ? "warning" : "muted"
  const icon = value === "high" ? "alert" : value === "medium" ? "flag" : "minus"
  return <span className={`chip ${tone}`}><Icon name={icon} />{t(`severity.${value}`)}</span>
}

/** Scores are 0-100. tone "risk" (default): high is worse. tone "quality": high is better. */
export function ScoreBar({ value, max = 100, tone = "risk" }: { value?: number | null; max?: number; tone?: "risk" | "quality" }) {
  const { fmtNum } = useI18n()
  if (value === null || value === undefined) return <span className="faint">—</span>
  const pct = Math.max(0, Math.min(100, (value / max) * 100))
  const color = tone === "quality"
    ? (pct >= 80 ? "var(--ok)" : pct >= 50 ? "var(--warning)" : "var(--critical)")
    : (pct >= 55 ? "var(--critical)" : pct >= 25 ? "var(--warning)" : "var(--accent)")
  return (
    <span className="row" style={{ gap: 8, minWidth: 110 }} aria-label={`${fmtNum(value, 1)} / ${max}`}>
      <span className="bar" style={{ width: 64 }}><span style={{ width: `${pct}%`, background: color }} /></span>
      <span className="mono">{fmtNum(value, 0)}</span>
    </span>
  )
}

// ------------------------------------------------------------------ states

export function Loading({ rows = 4 }: { rows?: number }) {
  const { t } = useI18n()
  return (
    <div className="col" role="status" aria-live="polite">
      <span className="sr-only">{t("common.loading")}</span>
      {Array.from({ length: rows }, (_, i) => <div key={i} className="skeleton" style={{ width: `${90 - i * 9}%` }} />)}
    </div>
  )
}

export function Empty({ message, icon = "inbox" }: { message?: string; icon?: string }) {
  const { t } = useI18n()
  return <div className="state"><Icon name={icon} /><p>{message ?? t("common.empty")}</p></div>
}

export function ErrorState({ error, onRetry }: { error: unknown; onRetry?: () => void }) {
  const { t } = useI18n()
  const e = error instanceof ApiError ? error : null
  if (e?.status === 403) return <Forbidden />
  if (e?.status === 404) return <Empty icon="search" message={t("common.not_found")} />
  return (
    <div className="state error" role="alert">
      <Icon name="alert" />
      <p>{e ? errorMessage(t, e) : t("common.error")}</p>
      {e?.requestId && <p className="small faint">{t("common.request_id")}: <code>{e.requestId}</code></p>}
      {onRetry && <button className="btn" onClick={onRetry}><Icon name="refresh" />{t("common.retry")}</button>}
    </div>
  )
}

export function Forbidden() {
  const { t } = useI18n()
  return (
    <div className="state">
      <Icon name="lock" />
      <p>{t("common.forbidden")}</p>
      <p className="small faint">{t("common.forbidden_hint")}</p>
    </div>
  )
}

export function errorMessage(t: (k: string) => string, e: unknown): string {
  if (e instanceof ApiError) return en[`err.${e.code}`] ? t(`err.${e.code}`) : e.message
  return String(e)
}

// ------------------------------------------------------------------ layout helpers

export function PageHead({ title, sub, actions }: { title: string; sub?: string; actions?: ReactNode }) {
  return (
    <div className="page-head">
      <div>
        <h1>{title}</h1>
        {sub && <p className="sub">{sub}</p>}
      </div>
      {actions && <div className="actions">{actions}</div>}
    </div>
  )
}

export function Card({ title, meta, children, className = "", actions }: { title?: ReactNode; meta?: ReactNode; children: ReactNode; className?: string; actions?: ReactNode }) {
  return (
    <section className={`card ${className}`}>
      {(title || meta || actions) && (
        <div className="card-head">
          {title && <h2>{title}</h2>}
          {meta && <span className="meta">{meta}</span>}
          {actions && <div className="row right">{actions}</div>}
        </div>
      )}
      {children}
    </section>
  )
}

export function Stat({ label, value, hint, tone }: { label: string; value: ReactNode; hint?: ReactNode; tone?: string }) {
  return (
    <div className="card raised stat">
      <span className="label">{label}</span>
      <span className="value" style={tone ? { color: `var(--${tone})` } : undefined}>{value}</span>
      {hint && <span className="hint">{hint}</span>}
    </div>
  )
}

export function Tabs({ tabs, value, onChange }: { tabs: { id: string; label: string }[]; value: string; onChange: (id: string) => void }) {
  const refs = useRef<(HTMLButtonElement | null)[]>([])
  const { dir } = useI18n()
  return (
    <div className="tabs" role="tablist">
      {tabs.map((tb, i) => (
        <button key={tb.id} ref={(el) => { refs.current[i] = el }} role="tab" className="tab" aria-selected={value === tb.id}
          tabIndex={value === tb.id ? 0 : -1} onClick={() => onChange(tb.id)}
          onKeyDown={(e) => {
            const fwd = dir === "rtl" ? "ArrowLeft" : "ArrowRight"
            const back = dir === "rtl" ? "ArrowRight" : "ArrowLeft"
            if (e.key !== fwd && e.key !== back) return
            const n = (i + (e.key === fwd ? 1 : -1) + tabs.length) % tabs.length
            onChange(tabs[n].id)
            refs.current[n]?.focus()
          }}>
          {tb.label}
        </button>
      ))}
    </div>
  )
}

export function KV({ items }: { items: [string, ReactNode][] }) {
  return (
    <dl className="kv">
      {items.map(([k, v]) => [<dt key={`k${k}`}>{k}</dt>, <dd key={`v${k}`}>{v ?? "—"}</dd>])}
    </dl>
  )
}

// ------------------------------------------------------------------ dialogs

export function Dialog({ title, children, onClose, wide, footer }: { title: string; children: ReactNode; onClose: () => void; wide?: boolean; footer?: ReactNode }) {
  const id = useId()
  const ref = useRef<HTMLDivElement>(null)
  useEffect(() => {
    const prev = document.activeElement as HTMLElement | null
    const first = ref.current?.querySelector<HTMLElement>("input, select, textarea, button")
    first?.focus()
    const onKey = (e: KeyboardEvent) => {
      if (e.key === "Escape") onClose()
      if (e.key === "Tab" && ref.current) {
        const els = Array.from(ref.current.querySelectorAll<HTMLElement>("a, button, input, select, textarea")).filter((x) => !x.hasAttribute("disabled"))
        if (!els.length) return
        const [f, l] = [els[0], els[els.length - 1]]
        if (e.shiftKey && document.activeElement === f) { e.preventDefault(); l.focus() }
        else if (!e.shiftKey && document.activeElement === l) { e.preventDefault(); f.focus() }
      }
    }
    document.addEventListener("keydown", onKey)
    return () => { document.removeEventListener("keydown", onKey); prev?.focus() }
  }, [onClose])
  return (
    <div className="backdrop" onMouseDown={(e) => { if (e.target === e.currentTarget) onClose() }}>
      <div className={`dialog ${wide ? "wide" : ""}`} role="dialog" aria-modal="true" aria-labelledby={id} ref={ref}>
        <div className="row"><h2 id={id}>{title}</h2><button className="btn ghost icon-btn right" onClick={onClose} aria-label="close"><Icon name="x" /></button></div>
        {children}
        {footer && <div className="row" style={{ justifyContent: "flex-end" }}>{footer}</div>}
      </div>
    </div>
  )
}

/** Dialog that collects a mandatory reason (min 5 chars) plus optional extra fields. */
export function ReasonDialog({ title, confirmLabel, onClose, onConfirm, children, danger, minLength = 5 }: {
  title: string; confirmLabel?: string; onClose: () => void; onConfirm: (reason: string) => Promise<unknown>; children?: ReactNode; danger?: boolean; minLength?: number
}) {
  const { t } = useI18n()
  const [reason, setReason] = useState("")
  const [busy, setBusy] = useState(false)
  const [err, setErr] = useState<unknown>(null)
  const ok = reason.trim().length >= minLength
  return (
    <Dialog title={title} onClose={onClose} footer={<>
      <button className="btn ghost" onClick={onClose}>{t("common.cancel")}</button>
      <button className={`btn ${danger ? "danger" : "primary"}`} disabled={!ok || busy} onClick={async () => {
        setBusy(true); setErr(null)
        try { await onConfirm(reason.trim()); onClose() } catch (e) { setErr(e) } finally { setBusy(false) }
      }}>{confirmLabel ?? t("common.confirm")}</button>
    </>}>
      {children}
      <label className="field">{t("common.reason")}
        <textarea className="input" value={reason} onChange={(e) => setReason(e.target.value)} maxLength={4000} aria-describedby="reason-hint" />
        <span id="reason-hint" className="faint small">{t("common.reason_hint")}</span>
      </label>
      {err !== null && <p className="form-error" role="alert"><Icon name="alert" />{errorMessage(t, err)}</p>}
    </Dialog>
  )
}

// ------------------------------------------------------------------ toasts

type Toast = { id: number; text: string; error?: boolean }
let pushToast: (t: Omit<Toast, "id">) => void = () => {}

export function toast(text: string, error = false) { pushToast({ text, error }) }

export function Toasts() {
  const [items, setItems] = useState<Toast[]>([])
  useEffect(() => {
    let n = 0
    pushToast = (tt) => {
      const id = ++n
      setItems((xs) => [...xs, { ...tt, id }])
      setTimeout(() => setItems((xs) => xs.filter((x) => x.id !== id)), 5000)
    }
  }, [])
  return (
    <div className="toasts" aria-live="polite">
      {items.map((x) => <div key={x.id} className={`toast ${x.error ? "error" : ""}`} role={x.error ? "alert" : "status"}><Icon name={x.error ? "alert" : "check"} />{x.text}</div>)}
    </div>
  )
}
