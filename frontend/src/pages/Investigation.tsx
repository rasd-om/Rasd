import { useQueryClient } from "@tanstack/react-query"
import { useState } from "react"
import { useNavigate } from "react-router-dom"
import { api } from "../api/client"
import { DataTable } from "../components/DataTable"
import { Icon } from "../components/Icon"
import { Chip, PageHead, ReasonDialog, StatusChip, toast } from "../components/ui"
import { useI18n } from "../i18n"
import { useAuth } from "../lib/auth"

// ----------------------------------------------------------------- identity review

type Candidate = {
  id: string; match_kind: string; score: number | null; confidence: string | null; status: string
  matched_fields: Record<string, unknown>; conflicts: Record<string, unknown>
  customer_a_id: string; customer_b_id: string | null
  customer_a_name: string | null; customer_a_name_ar: string | null; customer_b_name: string | null; customer_b_name_ar: string | null
  created_at: string
}

export function IdentityReviewPage() {
  const { t, locale, fmtNum } = useI18n()
  const nav = useNavigate()
  const qc = useQueryClient()
  const [status, setStatus] = useState("open")
  const [kind, setKind] = useState("")
  const [decide, setDecide] = useState<Candidate | null>(null)
  const nameA = (r: Candidate) => (locale === "ar" && r.customer_a_name_ar ? r.customer_a_name_ar : r.customer_a_name) ?? "—"
  const nameB = (r: Candidate) => (locale === "ar" && r.customer_b_name_ar ? r.customer_b_name_ar : r.customer_b_name) ?? "—"
  return (
    <>
      <PageHead title={t("idr.title")} sub={t("idr.sub")} />
      <div className="filters">
        <label className="field">{t("common.status")}
          <select className="input" value={status} onChange={(e) => setStatus(e.target.value)}>
            <option value="all">{t("common.all")}</option>
            {["open", "same_entity", "different_entities", "needs_verification", "false_positive", "confirmed_match"].map((s) => (
              <option key={s} value={s}>{t(`status.${s}`)}</option>
            ))}
          </select>
        </label>
        <label className="field">{t("idr.kind")}
          <select className="input" value={kind} onChange={(e) => setKind(e.target.value)}>
            <option value="">{t("common.all")}</option>
            {["exact_identifier", "identifier_conflict", "name_similarity", "screening"].map((s) => <option key={s} value={s}>{t(`match.${s}`)}</option>)}
          </select>
        </label>
      </div>
      <DataTable<Candidate>
        path="/identity-candidates"
        params={{ status, match_kind: kind }}
        defaultSort="-score"
        columns={[
          { key: "kind", label: t("idr.kind"), render: (r) => <Chip icon="id">{t(`match.${r.match_kind}`)}</Chip> },
          { key: "a", label: t("idr.a"), render: (r) => (
            <button className="btn ghost sm" onClick={() => nav(`/customers/${r.customer_a_id}`)}>{nameA(r)}</button>
          ) },
          { key: "b", label: t("idr.b"), render: (r) => (
            r.customer_b_id ? <button className="btn ghost sm" onClick={() => nav(`/customers/${r.customer_b_id}`)}>{nameB(r)}</button>
              : <span className="small muted">{Object.values(r.matched_fields ?? {}).map(String).join(" · ") || "—"}</span>
          ) },
          { key: "score", label: t("idr.score"), sort: "score", render: (r) => <span className="mono">{r.score != null ? fmtNum(r.score, 2) : "—"}</span> },
          { key: "conflicts", label: t("idr.conflicts"), render: (r) => (
            <span className="small faint">{Object.keys(r.conflicts ?? {}).map((k) => t(`field.${k}`)).join("، ") || "—"}</span>
          ) },
          { key: "status", label: t("common.status"), render: (r) => <StatusChip value={r.status} /> },
          { key: "act", label: t("common.actions"), render: (r) => (
            r.status === "open" ? <button className="btn sm" onClick={(e) => { e.stopPropagation(); setDecide(r) }}><Icon name="gavel" />{t("idr.decide")}</button> : null
          ) },
        ]}
      />
      {decide && <CandidateDialog candidate={decide} onClose={() => setDecide(null)} onDone={() => qc.invalidateQueries({ queryKey: ["/identity-candidates"] })} />}
    </>
  )
}

function CandidateDialog({ candidate, onClose, onDone }: { candidate: Candidate; onClose: () => void; onDone: () => void }) {
  const { t } = useI18n()
  const screening = candidate.match_kind === "screening"
  const options = screening ? ["false_positive", "confirmed_match", "needs_verification"] : ["same_entity", "different_entities", "needs_verification"]
  const [decision, setDecision] = useState("")
  return (
    <ReasonDialog title={t("idr.decide")} onClose={onClose} minLength={decision ? 5 : 99999}
      onConfirm={async (reason) => {
        await api(`/identity-candidates/${candidate.id}/decide`, { body: { decision, reason } })
        toast(t("common.queued"))
        onDone()
      }}>
      <p className="muted small">{t(`match.${candidate.match_kind}`)} · {candidate.customer_a_name} ↔ {candidate.customer_b_name ?? Object.values(candidate.matched_fields ?? {}).map(String).join(" ")}</p>
      <label className="field">{t("idr.decide")}
        <select className="input" value={decision} onChange={(e) => setDecision(e.target.value)} required>
          <option value="">—</option>
          {options.map((o) => <option key={o} value={o}>{t(`status.${o}`)}</option>)}
        </select>
      </label>
    </ReasonDialog>
  )
}

// ----------------------------------------------------------------- trade

type TradeRow = {
  id: string; invoice_ref: string | null; invoice_date: string | null; declared_amount_base: number; goods_category: string | null
  document_status: string; reconciliation_status: string; customer_name: string; customer_name_ar: string | null; customer_id: string
  counterparty_name: string | null
}

export function TradePage() {
  const { t, locale, fmtDate, fmtMoney } = useI18n()
  const { can } = useAuth()
  const nav = useNavigate()
  const qc = useQueryClient()
  const [recon, setRecon] = useState("")
  const [docStatus, setDocStatus] = useState("")
  const [review, setReview] = useState<TradeRow | null>(null)
  return (
    <>
      <PageHead title={t("trade.title")} sub={t("trade.sub")} />
      <div className="filters">
        <label className="field">{t("trade.reconciliation")}
          <select className="input" value={recon} onChange={(e) => setRecon(e.target.value)}>
            <option value="">{t("common.all")}</option>
            {["unreconciled", "reconciled", "discrepancy_confirmed", "explained", "needs_documents"].map((s) => <option key={s} value={s}>{t(`status.${s}`)}</option>)}
          </select>
        </label>
        <label className="field">{t("trade.documents")}
          <select className="input" value={docStatus} onChange={(e) => setDocStatus(e.target.value)}>
            <option value="">{t("common.all")}</option>
            {["complete", "partial", "missing", "contradictory"].map((s) => <option key={s} value={s}>{t(`status.${s}`)}</option>)}
          </select>
        </label>
      </div>
      <DataTable<TradeRow>
        path="/trade-records"
        params={{ reconciliation: recon, document_status: docStatus }}
        defaultSort="-invoice_date"
        columns={[
          { key: "inv", label: t("trade.invoice"), render: (r) => <code>{r.invoice_ref ?? "—"}</code> },
          { key: "date", label: t("common.date"), sort: "invoice_date", render: (r) => <span className="small muted">{fmtDate(r.invoice_date)}</span> },
          { key: "cust", label: t("common.customer"), render: (r) => (
            <button className="btn ghost sm" onClick={(e) => { e.stopPropagation(); nav(`/customers/${r.customer_id}?tab=trade`) }}>
              {locale === "ar" && r.customer_name_ar ? r.customer_name_ar : r.customer_name}
            </button>
          ) },
          { key: "goods", label: t("trade.goods"), render: (r) => r.goods_category ?? "—" },
          { key: "amount", label: t("trade.declared"), sort: "amount", render: (r) => <span className="mono">{fmtMoney(r.declared_amount_base)}</span> },
          { key: "cp", label: t("trade.counterparty"), render: (r) => r.counterparty_name ?? "—" },
          { key: "docs", label: t("trade.documents"), render: (r) => <StatusChip value={r.document_status} /> },
          { key: "rec", label: t("trade.reconciliation"), render: (r) => <StatusChip value={r.reconciliation_status} /> },
          { key: "act", label: t("common.actions"), render: (r) => (
            can("trade.review") ? <button className="btn sm" onClick={(e) => { e.stopPropagation(); setReview(r) }}><Icon name="check" />{t("trade.review")}</button> : null
          ) },
        ]}
      />
      {review && (
        <TradeReviewDialog row={review} onClose={() => setReview(null)} onDone={() => qc.invalidateQueries({ queryKey: ["/trade-records"] })} />
      )}
    </>
  )
}

function TradeReviewDialog({ row, onClose, onDone }: { row: TradeRow; onClose: () => void; onDone: () => void }) {
  const { t } = useI18n()
  const [status, setStatus] = useState("")
  return (
    <ReasonDialog title={t("trade.review")} onClose={onClose} minLength={status ? 5 : 99999}
      onConfirm={async (reason) => {
        await api(`/trade-records/${row.id}/review`, { body: { reconciliation_status: status, reason } })
        toast(t("common.queued"))
        onDone()
      }}>
      <label className="field">{t("trade.reconciliation")}
        <select className="input" value={status} onChange={(e) => setStatus(e.target.value)} required>
          <option value="">—</option>
          {["reconciled", "discrepancy_confirmed", "explained", "needs_documents"].map((s) => <option key={s} value={s}>{t(`status.${s}`)}</option>)}
        </select>
      </label>
    </ReasonDialog>
  )
}

// ----------------------------------------------------------------- digital assets

type AssetRow = {
  id: string; occurred_at: string; event_type: string; asset_symbol: string | null; amount_base: number | null
  provider_name: string | null; provider_licensed: boolean | null; provenance_status: string; verification_status: string
  customer_name: string; customer_name_ar: string | null; customer_id: string
}

export function AssetsPage() {
  const { t, locale, fmtDate, fmtMoney } = useI18n()
  const nav = useNavigate()
  const [prov, setProv] = useState("")
  return (
    <>
      <PageHead title={t("assets.title")} sub={t("assets.sub")} />
      <div className="filters">
        <label className="field">{t("assets.provenance")}
          <select className="input" value={prov} onChange={(e) => setProv(e.target.value)}>
            <option value="">{t("common.all")}</option>
            {["documented", "partial", "missing", "conflicting", "unavailable"].map((s) => <option key={s} value={s}>{t(`status.${s}`)}</option>)}
          </select>
        </label>
      </div>
      <DataTable<AssetRow>
        path="/digital-asset-events"
        params={{ provenance_status: prov }}
        defaultSort="-occurred"
        columns={[
          { key: "date", label: t("common.date"), sort: "occurred", render: (r) => <span className="small muted">{fmtDate(r.occurred_at)}</span> },
          { key: "cust", label: t("common.customer"), render: (r) => (
            <button className="btn ghost sm" onClick={() => nav(`/customers/${r.customer_id}?tab=assets`)}>
              {locale === "ar" && r.customer_name_ar ? r.customer_name_ar : r.customer_name}
            </button>
          ) },
          { key: "event", label: t("assets.event"), render: (r) => <span>{r.event_type}{r.asset_symbol ? ` · ${r.asset_symbol}` : ""}</span> },
          { key: "amount", label: t("common.amount"), sort: "amount", render: (r) => <span className="mono">{fmtMoney(r.amount_base)}</span> },
          { key: "provider", label: t("assets.provider"), render: (r) => (
            <span className="row">{r.provider_name ?? "—"}{r.provider_licensed === false && <Chip tone="warning" icon="alert">{t("common.no")}</Chip>}</span>
          ) },
          { key: "prov", label: t("assets.provenance"), render: (r) => <StatusChip value={r.provenance_status} /> },
          { key: "verif", label: t("field.verification_status"), render: (r) => <StatusChip value={r.verification_status} /> },
        ]}
      />
    </>
  )
}

// ----------------------------------------------------------------- baseline approvals

type Snapshot = {
  id: string; baseline_version: number; status: string; basis: string; reason: string | null; created_at: string
  baseline: { monthly_credit_median?: number; effective_from?: string }
  customer_id: string; customer_name: string; customer_name_ar: string | null
}

export function BaselinesPage() {
  const { t, locale, fmtDate, fmtMoney } = useI18n()
  const nav = useNavigate()
  const qc = useQueryClient()
  const [decide, setDecide] = useState<{ row: Snapshot; decision: "approved" | "rejected" } | null>(null)
  return (
    <>
      <PageHead title={t("beh.queue_title")} sub={t("beh.queue_sub")} />
      <DataTable<Snapshot>
        path="/behavior-snapshots"
        params={{ status: "proposed" }}
        defaultSort="-created"
        empty={t("common.empty")}
        columns={[
          { key: "cust", label: t("common.customer"), render: (r) => (
            <button className="btn ghost sm" onClick={() => nav(`/customers/${r.customer_id}?tab=behavior`)}>
              {locale === "ar" && r.customer_name_ar ? r.customer_name_ar : r.customer_name}
            </button>
          ) },
          { key: "v", label: t("common.version"), render: (r) => <span className="mono">v{r.baseline_version}</span> },
          { key: "value", label: t("beh.title"), render: (r) => <span className="mono">{fmtMoney(r.baseline?.monthly_credit_median ?? null)}</span> },
          { key: "basis", label: t("common.details"), render: (r) => <span className="small">{r.basis.replace(/_/g, " ")}</span> },
          { key: "created", label: t("common.created"), sort: "created", render: (r) => <span className="small muted">{fmtDate(r.created_at)}</span> },
          { key: "act", label: t("common.actions"), render: (r) => (
            <span className="row">
              <button className="btn sm primary" onClick={() => setDecide({ row: r, decision: "approved" })}><Icon name="check" />{t("beh.approve")}</button>
              <button className="btn sm danger" onClick={() => setDecide({ row: r, decision: "rejected" })}><Icon name="x" />{t("beh.reject")}</button>
            </span>
          ) },
        ]}
      />
      {decide && (
        <ReasonDialog title={decide.decision === "approved" ? t("beh.approve") : t("beh.reject")} danger={decide.decision === "rejected"}
          onClose={() => setDecide(null)}
          onConfirm={async (reason) => {
            await api(`/behavior-snapshots/${decide.row.id}/decide`, { body: { decision: decide.decision, reason } })
            toast(t("common.done"))
            qc.invalidateQueries({ queryKey: ["/behavior-snapshots"] })
          }} />
      )}
    </>
  )
}
