import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query"
import { useState } from "react"
import { Link } from "react-router-dom"
import { api } from "../api/client"
import { DataTable } from "../components/DataTable"
import { Icon } from "../components/Icon"
import { Card, Chip, ErrorState, Loading, PageHead, ReasonDialog, SeverityChip, StatusChip, errorMessage, toast } from "../components/ui"
import { useI18n } from "../i18n"
import { useAuth } from "../lib/auth"

type Source = { id: string; code: string; name: string; kind: string; authorized: boolean; available: boolean; is_synthetic: boolean; last_received_at: string | null; refresh_frequency: string | null }
type SchemaField = { name: string; kind: string; required: boolean; choices: string[] | null }
type Batch = { id: string; kind: string; filename: string; status: string; rows_total: number | null; rows_valid: number | null; rows_rejected: number | null; rows_duplicate: number | null; rows_committed: number | null; received_at: string; source_code: string; error: string | null; checksum: string }

export function IngestionPage() {
  const { t, fmtDate, fmtNum } = useI18n()
  const qc = useQueryClient()
  const [step, setStep] = useState(1)
  const [sourceId, setSourceId] = useState("")
  const [kind, setKind] = useState("")
  const [file, setFile] = useState<File | null>(null)
  const [mapping, setMapping] = useState("{}")
  const [batchId, setBatchId] = useState<string | null>(null)
  const [err, setErr] = useState<unknown>(null)

  const sources = useQuery({ queryKey: ["sources"], queryFn: () => api<Source[]>("/sources") })
  const schemas = useQuery({ queryKey: ["ing-schemas"], queryFn: () => api<Record<string, SchemaField[]>>("/ingestion/schemas") })
  const batch = useQuery({
    queryKey: ["batch", batchId],
    queryFn: () => api<{ batch: Batch; errors: { row_number: number; error_code: string; field: string | null; message: string }[] }>(`/ingestion/batches/${batchId}`),
    enabled: !!batchId,
    refetchInterval: (q) => (q.state.data && ["staged", "committing"].includes(q.state.data.batch.status) ? 2000 : false),
  })
  const upload = useMutation({
    mutationFn: async () => {
      const form = new FormData()
      form.append("file", file!)
      form.append("source_id", sourceId)
      form.append("kind", kind)
      form.append("mapping", mapping)
      return api<{ batch_id: string; duplicate_of_existing: boolean }>("/ingestion/batches", { form })
    },
    onSuccess: (r) => {
      setBatchId(r.batch_id)
      setStep(3)
      if (r.duplicate_of_existing) toast(t("ing.duplicate_file"))
      qc.invalidateQueries({ queryKey: ["/ingestion/batches"] })
    },
    onError: (e) => setErr(e),
  })
  const commit = useMutation({
    mutationFn: () => api(`/ingestion/batches/${batchId}/commit`, { method: "POST" }),
    onSuccess: () => { toast(t("common.queued")); batch.refetch() },
    onError: (e) => toast(errorMessage(t, e), true),
  })

  const fields = kind ? schemas.data?.[kind] ?? [] : []
  return (
    <>
      <PageHead title={t("ing.title")} sub={t("ing.sub")} />
      <Card title={`${step}. ${t(step === 1 ? "ing.step_source" : step === 2 ? "ing.step_file" : "ing.step_validate")}`}>
        {step === 1 && (
          <div className="col">
            {sources.isLoading ? <Loading /> : (
              <div className="grid g2">
                <label className="field">{t("ing.source")}
                  <select className="input" value={sourceId} onChange={(e) => setSourceId(e.target.value)}>
                    <option value="">—</option>
                    {sources.data?.filter((s) => s.authorized).map((s) => <option key={s.id} value={s.id}>{s.code} · {s.name}</option>)}
                  </select>
                </label>
                <label className="field">{t("ing.kind")}
                  <select className="input" value={kind} onChange={(e) => setKind(e.target.value)}>
                    <option value="">—</option>
                    {Object.keys(schemas.data ?? {}).map((k) => <option key={k} value={k}>{k.replace(/_/g, " ")}</option>)}
                  </select>
                </label>
              </div>
            )}
            <button className="btn primary" style={{ alignSelf: "flex-start" }} disabled={!sourceId || !kind} onClick={() => setStep(2)}>
              <Icon name="chevron" />{t("common.next")}
            </button>
          </div>
        )}
        {step === 2 && (
          <div className="col">
            <div className="row">
              <Chip icon="database">{sources.data?.find((s) => s.id === sourceId)?.code}</Chip>
              <Chip icon="list">{kind.replace(/_/g, " ")}</Chip>
            </div>
            <details open>
              <summary className="muted small">{t("ing.schema")}</summary>
              <div className="row" style={{ marginTop: 8 }}>
                {fields.map((f) => (
                  <Chip key={f.name} tone={f.required ? "accent" : ""} icon={f.required ? "star" : "minus"}>
                    {f.name}<span className="faint"> {f.kind}</span>
                  </Chip>
                ))}
              </div>
            </details>
            <label className="field">{t("ing.file")}
              <input className="input" type="file" accept=".csv,.json" onChange={(e) => setFile(e.target.files?.[0] ?? null)} />
            </label>
            <label className="field">{t("ing.mapping")}
              <textarea className="input mono" style={{ direction: "ltr", minHeight: 80 }} value={mapping} onChange={(e) => setMapping(e.target.value)} />
              <span className="faint small">{t("ing.mapping_hint")}</span>
            </label>
            {err !== null && <p className="form-error"><Icon name="alert" />{errorMessage(t, err)}</p>}
            <div className="row">
              <button className="btn ghost" onClick={() => setStep(1)}>{t("common.previous")}</button>
              <button className="btn primary" disabled={!file || upload.isPending} onClick={() => { setErr(null); upload.mutate() }}>
                <Icon name="upload" />{t("ing.upload")}
              </button>
            </div>
          </div>
        )}
        {step === 3 && batchId && (
          <div className="col">
            {batch.isLoading ? <Loading /> : batch.error ? <ErrorState error={batch.error} /> : (
              <>
                <div className="row">
                  <StatusChip value={batch.data!.batch.status} />
                  <Chip icon="file">{batch.data!.batch.filename}</Chip>
                  <code className="small faint">{batch.data!.batch.checksum.slice(0, 16)}…</code>
                </div>
                <div className="grid g4">
                  {([["ing.rows_total", "rows_total"], ["ing.rows_valid", "rows_valid"], ["ing.rows_rejected", "rows_rejected"], ["ing.rows_duplicate", "rows_duplicate"]] as const).map(([label, key]) => (
                    <div key={key} className="card stat">
                      <span className="label">{t(label)}</span>
                      <span className="value" style={{ fontSize: 22 }}>{fmtNum(batch.data!.batch[key] ?? 0)}</span>
                    </div>
                  ))}
                </div>
                {batch.data!.batch.error && <p className="form-error"><Icon name="alert" />{batch.data!.batch.error}</p>}
                {batch.data!.errors.length > 0 && (
                  <>
                    <h3>{t("ing.errors")}</h3>
                    <div className="table-wrap" style={{ maxHeight: 320, overflowY: "auto" }}>
                      <table className="table">
                        <thead><tr><th>#</th><th>{t("dq.field")}</th><th>{t("common.error")}</th></tr></thead>
                        <tbody>
                          {batch.data!.errors.slice(0, 200).map((e, i) => (
                            <tr key={i}><td className="mono">{e.row_number}</td><td>{e.field ?? "—"}</td>
                              <td className="small"><Chip tone="critical" icon="alert">{e.error_code}</Chip> {e.message}</td></tr>
                          ))}
                        </tbody>
                      </table>
                    </div>
                  </>
                )}
                <div className="row">
                  <button className="btn ghost" onClick={() => { setStep(1); setBatchId(null); setFile(null) }}>{t("common.close")}</button>
                  {batch.data!.batch.status === "validated" && (batch.data!.batch.rows_valid ?? 0) > 0 && (
                    <button className="btn primary" disabled={commit.isPending} onClick={() => commit.mutate()}>
                      <Icon name="check" />{t("ing.commit")} ({fmtNum(batch.data!.batch.rows_valid ?? 0)})
                    </button>
                  )}
                </div>
              </>
            )}
          </div>
        )}
      </Card>
      <Card title={t("ing.batches")}>
        <DataTable<Batch>
          path="/ingestion/batches"
          defaultSort="-received"
          pageSize={10}
          onRowClick={(r) => { setBatchId(r.id); setStep(3) }}
          columns={[
            { key: "file", label: t("ing.file"), render: (r) => <span className="col" style={{ gap: 0 }}><span>{r.filename}</span><span className="faint small">{r.source_code} · {r.kind}</span></span> },
            { key: "status", label: t("common.status"), render: (r) => <StatusChip value={r.status} /> },
            { key: "rows", label: t("ing.rows_total"), render: (r) => <span className="mono">{fmtNum(r.rows_total ?? 0)}</span> },
            { key: "valid", label: t("ing.rows_valid"), render: (r) => <span className="mono">{fmtNum(r.rows_valid ?? 0)}</span> },
            { key: "committed", label: t("ing.rows_committed"), render: (r) => <span className="mono">{fmtNum(r.rows_committed ?? 0)}</span> },
            { key: "received", label: t("common.created"), sort: "received", render: (r) => <span className="small muted">{fmtDate(r.received_at, true)}</span> },
          ]}
        />
      </Card>
    </>
  )
}

// ----------------------------------------------------------------- quality center

type Issue = {
  id: string; record_type: string; field: string | null; issue_type: string; severity: string; status: string
  due_at: string | null; created_at: string; customer_name: string | null; customer_name_ar: string | null; customer_external_id: string | null
  customer_id: string | null; resolution: string | null
}

export function QualityPage() {
  const { t, locale, fmtDate, fmtNum } = useI18n()
  const { can } = useAuth()
  const qc = useQueryClient()
  const [status, setStatus] = useState("open")
  const [issueType, setIssueType] = useState("")
  const [severity, setSeverity] = useState("")
  const [act, setAct] = useState<{ row: Issue; action: "waive" | "resolve" } | null>(null)
  const summary = useQuery({
    queryKey: ["quality-summary"],
    queryFn: () => api<{
      by_type: { issue_type: string; severity: string; count: number }[]
      by_field: { field: string | null; count: number }[]
      score_histogram: { bucket: number; count: number }[]
      source_staleness: { metric: string; label: string; value: number }[]
    }>("/quality/summary"),
  })
  return (
    <>
      <PageHead title={t("dq.title")} sub={t("dq.sub")} />
      <div className="grid g3">
        <Card title={t("dq.by_type")}>
          {summary.isLoading ? <Loading rows={3} /> : (
            <div className="col" style={{ gap: 6 }}>
              {summary.data?.by_type.map((r, i) => (
                <div key={i} className="row small">
                  <SeverityChip value={r.severity} />
                  <span>{t(`issue.${r.issue_type}`)}</span>
                  <span className="right mono">{fmtNum(r.count)}</span>
                </div>
              ))}
            </div>
          )}
        </Card>
        <Card title={t("dq.by_field")}>
          <div className="col" style={{ gap: 6 }}>
            {summary.data?.by_field.slice(0, 10).map((r, i) => (
              <div key={i} className="row small"><span>{r.field ? t(`field.${r.field}`) : "—"}</span><span className="right mono">{fmtNum(r.count)}</span></div>
            ))}
          </div>
        </Card>
        <Card title={t("dq.staleness")}>
          <div className="col" style={{ gap: 6 }}>
            {summary.data?.source_staleness.map((r, i) => (
              <div key={i} className="row small">
                <span>{r.label}</span>
                <span className="right mono">{r.value < 0 ? "—" : fmtNum(r.value, 1)}</span>
              </div>
            ))}
          </div>
        </Card>
      </div>
      <div className="filters">
        <label className="field">{t("common.status")}
          <select className="input" value={status} onChange={(e) => setStatus(e.target.value)}>
            <option value="open">{t("common.open")}</option>
            {["assigned", "awaiting_verification", "resolved", "waived"].map((s) => <option key={s} value={s}>{t(`status.${s === "assigned" ? "assigned_issue" : s}`)}</option>)}
            <option value="all">{t("common.all")}</option>
          </select>
        </label>
        <label className="field">{t("dq.issue")}
          <select className="input" value={issueType} onChange={(e) => setIssueType(e.target.value)}>
            <option value="">{t("common.all")}</option>
            {["missing", "stale", "expired", "contradictory", "duplicate", "unreconciled"].map((s) => <option key={s} value={s}>{t(`issue.${s}`)}</option>)}
          </select>
        </label>
        <label className="field">{t("dq.severity")}
          <select className="input" value={severity} onChange={(e) => setSeverity(e.target.value)}>
            <option value="">{t("common.all")}</option>
            {["high", "medium", "low"].map((s) => <option key={s} value={s}>{t(`severity.${s}`)}</option>)}
          </select>
        </label>
      </div>
      <DataTable<Issue>
        path="/quality/issues"
        params={{ status, issue_type: issueType, severity }}
        defaultSort="-created"
        columns={[
          { key: "sev", label: t("dq.severity"), render: (r) => <SeverityChip value={r.severity} /> },
          { key: "issue", label: t("dq.issue"), render: (r) => <span>{t(`issue.${r.issue_type}`)}<span className="faint small"> · {r.record_type}</span></span> },
          { key: "field", label: t("dq.field"), render: (r) => (r.field ? t(`field.${r.field}`) : "—") },
          { key: "cust", label: t("common.customer"), render: (r) => (
            r.customer_id ? <Link to={`/customers/${r.customer_id}`}>{locale === "ar" && r.customer_name_ar ? r.customer_name_ar : r.customer_name}</Link> : "—"
          ) },
          { key: "status", label: t("common.status"), render: (r) => <StatusChip value={r.status === "assigned" ? "assigned_issue" : r.status} /> },
          { key: "due", label: t("common.due"), sort: "due", render: (r) => <span className="small muted">{fmtDate(r.due_at)}</span> },
          { key: "act", label: t("common.actions"), render: (r) => (
            can("quality.manage") && !["resolved", "waived"].includes(r.status) ? (
              <span className="row" onClick={(e) => e.stopPropagation()}>
                <button className="btn sm ghost" onClick={async () => {
                  try { await api(`/quality/issues/${r.id}/actions`, { body: { action: "assign", reason: "Assigned for follow-up" } }); qc.invalidateQueries({ queryKey: ["/quality/issues"] }) }
                  catch (e) { toast(errorMessage(t, e), true) }
                }}><Icon name="user" />{t("dq.assign")}</button>
                <button className="btn sm ghost" onClick={() => setAct({ row: r, action: "waive" })}><Icon name="minus" />{t("dq.waive")}</button>
                <button className="btn sm ghost" onClick={() => setAct({ row: r, action: "resolve" })}><Icon name="check" />{t("dq.resolve")}</button>
              </span>
            ) : null
          ) },
        ]}
      />
      {act && (
        <ReasonDialog title={act.action === "waive" ? t("dq.waive") : t("dq.resolve")} danger={act.action === "waive"}
          onClose={() => setAct(null)}
          onConfirm={async (reason) => {
            await api(`/quality/issues/${act.row.id}/actions`, { body: { action: act.action, reason } })
            toast(t("common.done"))
            qc.invalidateQueries({ queryKey: ["/quality/issues"] })
            qc.invalidateQueries({ queryKey: ["quality-summary"] })
          }} />
      )}
    </>
  )
}
