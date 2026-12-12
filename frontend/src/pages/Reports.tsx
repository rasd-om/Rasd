import { useQuery, useQueryClient } from "@tanstack/react-query"
import { useState } from "react"
import { useNavigate, useParams } from "react-router-dom"
import { api, download } from "../api/client"
import { DataTable } from "../components/DataTable"
import { Icon } from "../components/Icon"
import { EvidenceList, type Evidence } from "../components/Signals"
import { Card, Chip, ErrorState, Loading, PageHead, ReasonDialog, StatusChip, errorMessage, toast } from "../components/ui"
import { useI18n } from "../i18n"
import { useAuth } from "../lib/auth"

type ReportRow = { id: string; reference: string; kind: string; status: string; current_version: number; case_reference: string; author_name: string | null; updated_at: string }

export function ReportsPage() {
  const { t, fmtDate } = useI18n()
  const nav = useNavigate()
  const [status, setStatus] = useState("")
  return (
    <>
      <PageHead title={t("reports.title")} sub={t("reports.sub")} />
      <div className="filters">
        <label className="field">{t("common.status")}
          <select className="input" value={status} onChange={(e) => setStatus(e.target.value)}>
            <option value="">{t("common.all")}</option>
            {["draft", "pending_approval", "approved", "rejected"].map((s) => <option key={s} value={s}>{t(`status.${s}`)}</option>)}
          </select>
        </label>
      </div>
      <DataTable<ReportRow>
        path="/reports"
        params={{ status }}
        defaultSort="-updated"
        onRowClick={(r) => nav(`/reports/${r.id}`)}
        columns={[
          { key: "ref", label: t("cases.reference"), render: (r) => <code>{r.reference}</code> },
          { key: "case", label: t("cases.title"), render: (r) => <code>{r.case_reference}</code> },
          { key: "kind", label: t("reports.kind"), render: (r) => <Chip icon="file">{t(`kind.${r.kind}`)}</Chip> },
          { key: "status", label: t("common.status"), render: (r) => <StatusChip value={r.status} /> },
          { key: "v", label: t("common.version"), render: (r) => <span className="mono">v{r.current_version}</span> },
          { key: "author", label: t("audit.actor"), render: (r) => r.author_name ?? "—" },
          { key: "updated", label: t("common.updated"), sort: "updated", render: (r) => <span className="small muted">{fmtDate(r.updated_at, true)}</span> },
        ]}
      />
    </>
  )
}

type Content = {
  kind_notice: string
  case: { reference: string; status: string; priority: string }
  assessment: Record<string, unknown>
  facts: { key: string; params: Record<string, unknown>; evidence_ids?: string[] }[]
  indicators: { code: string; agent: string; params: Record<string, unknown>; evidence_ids: string[]; verification_state?: string }[]
  counter_evidence: { code: string; agent: string; evidence_ids: string[] }[]
  missing_evidence: { code: string; agent: string; params: Record<string, unknown> }[]
  analyst_narrative: string
  generated_at: string
}

export function ReportDetailPage() {
  const { id = "" } = useParams()
  const { t, fmtDate } = useI18n()
  const { can } = useAuth()
  const qc = useQueryClient()
  const [narrative, setNarrative] = useState<string | null>(null)
  const [decide, setDecide] = useState<"approved" | "rejected" | null>(null)
  const [exporting, setExporting] = useState<"json" | "md" | null>(null)
  const q = useQuery({
    queryKey: ["report", id],
    queryFn: () => api<{ report: { id: string; reference: string; kind: string; status: string; current_version: number; submitted_externally: boolean; case_id: string }; version: { version: number; content: Content; evidence_refs: string[] }; versions: { id: string; version: number; change_note: string | null; created_at: string; generated_by: string }[] }>(`/reports/${id}`),
  })
  const ev = useQuery({
    queryKey: ["report-evidence", id, q.data?.version.version],
    queryFn: async () => {
      const ids = q.data!.version.evidence_refs.slice(0, 200)
      if (!ids.length) return {} as Record<string, Evidence>
      const rows = await api<Evidence[]>("/evidence/batch", { body: ids })
      return Object.fromEntries(rows.map((r) => [r.id, r]))
    },
    enabled: !!q.data,
  })
  if (q.isLoading) return <Loading rows={8} />
  if (q.error) return <ErrorState error={q.error} onRetry={() => q.refetch()} />
  const { report, version } = q.data!
  const c = version.content
  const editable = report.status === "draft" || report.status === "rejected"
  const text = narrative ?? c.analyst_narrative ?? ""
  return (
    <>
      <PageHead title={report.reference} sub={`${t(`kind.${report.kind}`)} · v${version.version}`} actions={<>
        {editable && can("reports.draft") && (
          <button className="btn primary" onClick={async () => {
            try { await api(`/reports/${id}/submit`, { method: "POST" }); toast(t("reports.submit")); qc.invalidateQueries({ queryKey: ["report", id] }) }
            catch (e) { toast(errorMessage(t, e), true) }
          }}><Icon name="upload" />{t("reports.submit")}</button>
        )}
        {report.status === "pending_approval" && can("reports.approve") && <>
          <button className="btn primary" onClick={() => setDecide("approved")}><Icon name="check" />{t("reports.approve")}</button>
          <button className="btn danger" onClick={() => setDecide("rejected")}><Icon name="x" />{t("reports.reject")}</button>
        </>}
        {report.status === "approved" && can("reports.export") && <>
          <button className="btn" onClick={() => setExporting("json")}><Icon name="download" />{t("reports.export_json")}</button>
          <button className="btn" onClick={() => setExporting("md")}><Icon name="download" />{t("reports.export_md")}</button>
        </>}
      </>} />
      <div className="row">
        <StatusChip value={report.status} />
        <Chip tone="warning" icon="info">{t("reports.not_submitted")}</Chip>
        <span className="faint small">{fmtDate(c.generated_at, true)}</span>
      </div>
      <Card className="raised"><p className="small" style={{ color: "var(--warning)" }}><Icon name="alert" size={14} /> {c.kind_notice}</p></Card>

      <div className="grid g2">
        <Card title={t("reports.facts")}>
          <div className="col" style={{ gap: 10 }}>
            {c.facts.map((f, i) => (
              <div key={i} className="signal info">
                <span>{t(f.key)}</span>
                <div className="row small faint" style={{ gap: 10, marginTop: 4 }}>
                  {Object.entries(f.params ?? {}).map(([k, v]) => <span key={k}>{k.replace(/_/g, " ")}: <span className="mono">{String(v)}</span></span>)}
                </div>
                {f.evidence_ids?.length ? <div style={{ marginTop: 6 }}><EvidenceList ids={f.evidence_ids} evidence={ev.data ?? {}} /></div> : null}
              </div>
            ))}
          </div>
        </Card>
        <Card title={t("reports.indicators")}>
          {!c.indicators.length ? <p className="muted small">{t("common.none")}</p> : (
            <div className="col" style={{ gap: 10 }}>
              {c.indicators.map((s, i) => (
                <div key={i} className="signal risk">
                  <span>{t(`sig.${s.code}`)}</span>
                  <span className="faint small"> · {t(`agent.${s.agent}`)}</span>
                  <div style={{ marginTop: 6 }}><EvidenceList ids={s.evidence_ids} evidence={ev.data ?? {}} /></div>
                </div>
              ))}
            </div>
          )}
        </Card>
        <Card title={t("reports.counter")}>
          {!c.counter_evidence.length ? <p className="muted small">{t("common.none")}</p> : (
            <div className="col" style={{ gap: 10 }}>
              {c.counter_evidence.map((s, i) => (
                <div key={i} className="signal opposing">
                  <span>{t(`sig.${s.code}`)}</span>
                  <div style={{ marginTop: 6 }}><EvidenceList ids={s.evidence_ids} evidence={ev.data ?? {}} /></div>
                </div>
              ))}
            </div>
          )}
        </Card>
        <Card title={t("reports.missing")}>
          {!c.missing_evidence.length ? <p className="muted small">{t("common.none")}</p> : (
            <ul className="col" style={{ gap: 6, margin: 0, paddingInlineStart: 18 }}>
              {c.missing_evidence.map((s, i) => (
                <li key={i} className="small">{s.code === "missing_field" ? t(`field.${String(s.params.field)}`) : t(`sig.${s.code}`)}</li>
              ))}
            </ul>
          )}
        </Card>
      </div>

      <Card title={t("reports.narrative")} meta={`v${version.version}`}>
        {editable && can("reports.draft") ? (
          <div className="col">
            <textarea className="input" style={{ minHeight: 200 }} value={text} maxLength={20000} onChange={(e) => setNarrative(e.target.value)} />
            <button className="btn primary" style={{ alignSelf: "flex-start" }} disabled={narrative === null} onClick={async () => {
              try {
                await api(`/reports/${id}/narrative`, { method: "PUT", body: { narrative: text, expected_version: version.version } })
                setNarrative(null)
                toast(t("common.save"))
                qc.invalidateQueries({ queryKey: ["report", id] })
              } catch (e) { toast(errorMessage(t, e), true) }
            }}><Icon name="check" />{t("common.save")}</button>
          </div>
        ) : (
          <p style={{ whiteSpace: "pre-wrap" }}>{c.analyst_narrative || <span className="muted">{t("common.empty")}</span>}</p>
        )}
      </Card>

      {decide && (
        <ReasonDialog title={decide === "approved" ? t("reports.approve") : t("reports.reject")} danger={decide === "rejected"}
          onClose={() => setDecide(null)}
          onConfirm={async (reason) => {
            await api(`/reports/${id}/decision`, { body: { decision: decide, reason } })
            toast(t("common.done"))
            qc.invalidateQueries({ queryKey: ["report", id] })
          }} />
      )}
      {exporting && (
        <ReasonDialog title={t("reports.export")} onClose={() => setExporting(null)}
          onConfirm={async (reason) => { await download(`/reports/${id}/export`, { format: exporting, reason }); toast(t("common.download")) }} />
      )}
    </>
  )
}
