import { useState } from "react"
import { useI18n } from "../i18n"
import { Icon } from "./Icon"
import { Chip, Dialog, StatusChip } from "./ui"

export type Signal = {
  code: string
  agent: string
  kind: string
  category: string
  direction: string
  route_hint: string
  next_action: string
  strength: number
  confidence: string
  verification_state: string
  params: Record<string, unknown>
  evidence_ids: string[]
  missing: string[]
}

export type AgentResult = {
  agent: string
  agent_version: string
  status: string
  signals: Signal[]
  evidence_ids: string[]
  counterevidence_ids: string[]
  missing_fields: string[]
  uncertainty: string
  recommended_next_action: string | null
  duration_ms: number | null
  error: string | null
}

export type Evidence = {
  id: string
  kind: string
  source_table: string
  source_record_id: string
  observed_at: string | null
  summary: { key?: string; params?: Record<string, unknown> }
  verification_status: string
  classification: string
  document_id: string | null
  data?: Record<string, unknown>
}

// Mirrors the dictionary's fallback so an untranslated value is shown exactly as stored
// (e.g. an agent's new enum) instead of a prettified guess at its meaning.
const humaniseFallback = (v: string) => v.replace(/_/g, " ").replace(/^\w/, (c) => c.toUpperCase())

function Params({ params }: { params: Record<string, unknown> }) {
  const { t, fmtNum } = useI18n()
  const entries = Object.entries(params ?? {}).filter(([, v]) => v !== null && v !== undefined && v !== "")
  if (!entries.length) return null
  // A parameter with no label in the dictionary falls back to a humanised form of its own key, so an
  // agent can add one without the interface breaking or showing a raw identifier.
  const show = (v: unknown): string => {
    if (typeof v === "boolean") return t(v ? "common.yes" : "common.no")
    if (typeof v === "number") return fmtNum(v, 2)
    if (typeof v === "object") return JSON.stringify(v).slice(0, 90)
    const str = String(v)
    const approved = str.match(/^approved_v(\d+)$/)
    if (approved) return t("paramval.approved", { v: approved[1] })
    return t(`paramval.${str}`) === humaniseFallback(str) ? str.slice(0, 60) : t(`paramval.${str}`)
  }
  return (
    <div className="row small faint" style={{ gap: 12 }}>
      {entries.slice(0, 8).map(([k, v]) => (
        <span key={k}>{t(`param.${k}`)}: <span className="mono">{show(v)}</span></span>
      ))}
    </div>
  )
}

export function EvidenceList({ ids, evidence }: { ids: string[]; evidence: Record<string, Evidence> }) {
  const { t, fmtDate } = useI18n()
  const [open, setOpen] = useState<Evidence | null>(null)
  if (!ids.length) return null
  return (
    <>
      <div className="row" style={{ gap: 6 }}>
        {ids.map((id) => {
          const e = evidence[id]
          return (
            <button key={id} className="chip" style={{ cursor: e ? "pointer" : "default" }} onClick={() => e && setOpen(e)} disabled={!e}>
              <Icon name="file" />
              {e ? t(e.summary?.key ?? `evidence.${e.kind}`) : `${t("common.evidence")} ${id.slice(0, 8)}`}
            </button>
          )
        })}
      </div>
      {open && (
        <Dialog title={t(open.summary?.key ?? `evidence.${open.kind}`)} onClose={() => setOpen(null)}>
          <dl className="kv">
            <dt>{t("common.type")}</dt><dd>{open.kind}</dd>
            <dt>{t("common.source")}</dt><dd className="mono small">{open.source_table}:{open.source_record_id}</dd>
            <dt>{t("common.date")}</dt><dd>{fmtDate(open.observed_at, true)}</dd>
            <dt>{t("field.verification_status")}</dt><dd><StatusChip value={open.verification_status} /></dd>
            <dt>ID</dt><dd className="mono small">{open.id}</dd>
          </dl>
          <Params params={open.summary?.params ?? {}} />
          {open.data && Object.keys(open.data).length > 0 && (
            <details>
              <summary className="muted small">{t("common.details")}</summary>
              <pre className="mono small" style={{ overflowX: "auto", direction: "ltr" }}>{JSON.stringify(open.data, null, 2)}</pre>
            </details>
          )}
        </Dialog>
      )}
    </>
  )
}

export function SignalRow({ signal, evidence }: { signal: Signal; evidence: Record<string, Evidence> }) {
  const { t, fmtNum } = useI18n()
  const cls = signal.direction === "opposing" ? "opposing" : signal.kind
  return (
    <div className={`signal ${cls}`}>
      <div className="row">
        <strong>{t(`sig.${signal.code}`)}</strong>
        {signal.direction === "opposing" && <Chip tone="ok" icon="checkCircle">{t("reports.counter")}</Chip>}
        <span className="right row small faint" style={{ gap: 10 }}>
          <span>{t(`category.${signal.category}`)}</span>
          {signal.kind === "risk" && <span className="mono">{fmtNum(signal.strength, 2)}</span>}
        </span>
      </div>
      <Params params={signal.params} />
      <div className="row small" style={{ marginTop: 6, gap: 8 }}>
        {signal.next_action && signal.next_action !== "none" && <Chip icon="chevron">{t(`next.${signal.next_action}`)}</Chip>}
        {signal.verification_state && signal.verification_state !== "unverified" && <StatusChip value={signal.verification_state} />}
        {signal.missing?.length > 0 && <Chip tone="warning" icon="alert">{signal.missing.map((m) => t(`field.${m}`)).join("، ")}</Chip>}
      </div>
      <div style={{ marginTop: 8 }}><EvidenceList ids={signal.evidence_ids ?? []} evidence={evidence} /></div>
    </div>
  )
}

export function AgentCard({ result, evidence }: { result: AgentResult; evidence: Record<string, Evidence> }) {
  const { t, fmtNum } = useI18n()
  return (
    <section className="card">
      <div className="card-head">
        <h3>{t(`agent.${result.agent}`)}</h3>
        <StatusChip value={result.status} />
        <span className="meta">v{result.agent_version}{result.duration_ms != null ? ` · ${fmtNum(result.duration_ms, 2)} ms` : ""}</span>
      </div>
      {result.error && <p className="form-error"><Icon name="alert" />{result.error}</p>}
      {result.missing_fields?.length > 0 && (
        <p className="small muted" style={{ marginBottom: 8 }}>
          {t("cust.missing_fields")}: {result.missing_fields.map((f) => t(`field.${f}`)).join("، ")}
        </p>
      )}
      {!result.signals?.length ? <p className="muted small">{t("common.empty")}</p> : (
        <div className="col" style={{ gap: 8 }}>
          {result.signals.map((s, i) => <SignalRow key={`${s.code}-${i}`} signal={s} evidence={evidence} />)}
        </div>
      )}
    </section>
  )
}
