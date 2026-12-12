import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query"
import { useState } from "react"
import { useNavigate, useParams } from "react-router-dom"
import { api, newIdempotencyKey } from "../api/client"
import { DataTable } from "../components/DataTable"
import { Icon } from "../components/Icon"
import { Card, Chip, Dialog, ErrorState, KV, Loading, PageHead, ReasonDialog, StatusChip, errorMessage, toast } from "../components/ui"
import { useI18n } from "../i18n"

type Options = { fields: string[]; documents: string[]; reason_codes: string[] }

export function VerificationRequestDialog({ customerId, caseId, onClose }: { customerId: string; caseId?: string; onClose: () => void }) {
  const { t } = useI18n()
  const qc = useQueryClient()
  const opts = useQuery({ queryKey: ["verif-options"], queryFn: () => api<Options>("/verification/options") })
  const officers = useQuery({ queryKey: ["assignable", "branch"], queryFn: () => api<{ id: string; display_name: string; branch_code: string | null }[]>("/assignable-users?role=branch_officer") })
  const [fields, setFields] = useState<string[]>([])
  const [docs, setDocs] = useState<string[]>([])
  const [reasonCode, setReasonCode] = useState("kyc_refresh")
  const [instructions, setInstructions] = useState("")
  const [dueDays, setDueDays] = useState(5)
  const [recipient, setRecipient] = useState("")
  const [err, setErr] = useState<unknown>(null)
  const [busy, setBusy] = useState(false)
  const valid = fields.length + docs.length > 0
  return (
    <Dialog title={t("verif.new")} onClose={onClose} wide footer={
      <>
        <button className="btn ghost" onClick={onClose}>{t("common.cancel")}</button>
        <button className="btn primary" disabled={!valid || busy} onClick={async () => {
          setBusy(true); setErr(null)
          try {
            await api("/verification-requests", {
              body: {
                customer_id: customerId, case_id: caseId ?? null, fields, documents: docs, reason_code: reasonCode,
                instructions: instructions.trim() || null, due_days: dueDays, recipient_id: recipient || null,
              },
              headers: { "Idempotency-Key": newIdempotencyKey("vr") },
            })
            toast(t("common.done"))
            qc.invalidateQueries({ queryKey: ["customer", customerId] })
            qc.invalidateQueries({ queryKey: ["case", caseId] })
            onClose()
          } catch (e) { setErr(e) } finally { setBusy(false) }
        }}>{t("common.submit")}</button>
      </>
    }>
      {opts.isLoading ? <Loading /> : (
        <>
          <fieldset style={{ border: "none", padding: 0 }}>
            <legend className="muted small">{t("verif.fields")}</legend>
            <div className="row">
              {opts.data?.fields.map((f) => (
                <label key={f} className="check">
                  <input type="checkbox" checked={fields.includes(f)} onChange={(e) => setFields((x) => (e.target.checked ? [...x, f] : x.filter((y) => y !== f)))} />
                  {t(`field.${f}`)}
                </label>
              ))}
            </div>
          </fieldset>
          <fieldset style={{ border: "none", padding: 0 }}>
            <legend className="muted small">{t("verif.documents")}</legend>
            <div className="row">
              {opts.data?.documents.map((f) => (
                <label key={f} className="check">
                  <input type="checkbox" checked={docs.includes(f)} onChange={(e) => setDocs((x) => (e.target.checked ? [...x, f] : x.filter((y) => y !== f)))} />
                  {f.replace(/_/g, " ")}
                </label>
              ))}
            </div>
          </fieldset>
          <div className="grid g2">
            <label className="field">{t("verif.reason_code")}
              <select className="input" value={reasonCode} onChange={(e) => setReasonCode(e.target.value)}>
                {opts.data?.reason_codes.map((r) => <option key={r} value={r}>{r.replace(/_/g, " ")}</option>)}
              </select>
            </label>
            <label className="field">{t("verif.due_days")}
              <input className="input" type="number" min={1} max={30} value={dueDays} onChange={(e) => setDueDays(Number(e.target.value))} />
            </label>
          </div>
          <label className="field">{t("verif.recipient")}
            <select className="input" value={recipient} onChange={(e) => setRecipient(e.target.value)}>
              <option value="">{t("verif.auto_recipient")}</option>
              {officers.data?.map((o) => <option key={o.id} value={o.id}>{o.display_name}{o.branch_code ? ` · ${o.branch_code}` : ""}</option>)}
            </select>
          </label>
          <label className="field">{t("verif.instructions")}
            <textarea className="input" value={instructions} onChange={(e) => setInstructions(e.target.value)} maxLength={1000} />
          </label>
          {err !== null && <p className="form-error" role="alert"><Icon name="alert" />{errorMessage(t, err)}</p>}
        </>
      )}
    </Dialog>
  )
}

type VR = { id: string; reference: string; status: string; due_at: string; customer_name: string; customer_name_ar: string | null; recipient_name: string | null; requested_fields: string[]; overdue: boolean; reason_code: string }

export function VerificationsPage() {
  const { t, locale, fmtDate } = useI18n()
  const nav = useNavigate()
  const [status, setStatus] = useState("")
  return (
    <>
      <PageHead title={t("verif.title")} sub={t("verif.sub")} />
      <div className="filters">
        <label className="field">{t("common.status")}
          <select className="input" value={status} onChange={(e) => setStatus(e.target.value)}>
            <option value="">{t("common.all")}</option>
            {["open", "submitted", "accepted"].map((s) => <option key={s} value={s}>{t(`status.${s}`)}</option>)}
          </select>
        </label>
      </div>
      <DataTable<VR>
        path="/verification-requests"
        params={{ status }}
        defaultSort="due"
        onRowClick={(r) => nav(`/verifications/${r.id}`)}
        columns={[
          { key: "ref", label: t("cases.reference"), render: (r) => <code>{r.reference}</code> },
          { key: "cust", label: t("common.customer"), render: (r) => (locale === "ar" && r.customer_name_ar ? r.customer_name_ar : r.customer_name) },
          { key: "fields", label: t("verif.fields"), render: (r) => <span className="small">{r.requested_fields.map((f) => t(`field.${f}`)).join("، ") || "—"}</span> },
          { key: "recipient", label: t("verif.recipient"), render: (r) => r.recipient_name ?? "—" },
          { key: "status", label: t("common.status"), render: (r) => <StatusChip value={r.status} /> },
          { key: "due", label: t("common.due"), sort: "due", render: (r) => (
            <span className={`small ${r.overdue ? "" : "muted"}`} style={r.overdue ? { color: "var(--critical)" } : undefined}>{fmtDate(r.due_at, true)}</span>
          ) },
        ]}
      />
    </>
  )
}

export function VerificationDetailPage() {
  const { id = "" } = useParams()
  const { t, fmtDate } = useI18n()
  const qc = useQueryClient()
  const [review, setReview] = useState<{ rid: string; decision: "accept" | "reject" } | null>(null)
  type Resp = { id: string; responder_id: string; field_values: Record<string, string>; unavailable_fields: Record<string, string>; explanation: string | null; review_status: string; review_reason: string | null; created_at: string; documents: { id: string; filename: string; content_type: string; size_bytes: number }[] }
  const q = useQuery({
    queryKey: ["verification", id],
    queryFn: () => api<{ request: Record<string, unknown> & { reference: string; status: string; due_at: string; requested_fields: string[]; requested_documents: string[]; instructions: string | null; reason_code: string; case_id: string | null }; responses: Resp[]; customer: { id: string; external_id: string; display_name: string; display_name_ar: string | null; branch_code: string | null } }>(`/verification-requests/${id}`),
  })
  if (q.isLoading) return <Loading rows={6} />
  if (q.error) return <ErrorState error={q.error} onRetry={() => q.refetch()} />
  const d = q.data!
  return (
    <>
      <PageHead title={d.request.reference} sub={`${d.customer.display_name} · ${d.customer.external_id}`} />
      <div className="row"><StatusChip value={d.request.status} /><Chip icon="clock">{t("common.due")}: {fmtDate(d.request.due_at, true)}</Chip>
        <Chip icon="info">{d.request.reason_code.replace(/_/g, " ")}</Chip></div>
      <Card title={t("verif.fields")}>
        <KV items={[
          [t("verif.fields"), d.request.requested_fields.map((f) => t(`field.${f}`)).join("، ") || "—"],
          [t("verif.documents"), d.request.requested_documents.join("، ") || "—"],
          [t("verif.instructions"), d.request.instructions ?? "—"],
        ]} />
      </Card>
      <Card title={t("verif.responses")}>
        {!d.responses.length ? <p className="muted">{t("common.empty")}</p> : (
          <div className="col">
            {d.responses.map((r) => (
              <div key={r.id} className="card raised">
                <div className="card-head">
                  <StatusChip value={r.review_status} />
                  <span className="meta">{fmtDate(r.created_at, true)}</span>
                </div>
                <KV items={[
                  ...Object.entries(r.field_values ?? {}).map(([k, v]) => [t(`field.${k}`), <strong key={k}>{v}</strong>] as [string, React.ReactNode]),
                  ...Object.entries(r.unavailable_fields ?? {}).map(([k, v]) => [t(`field.${k}`), <span key={k} className="muted">{t("verif.unavailable")}: {v}</span>] as [string, React.ReactNode]),
                  ...(r.explanation ? [[t("verif.explanation"), r.explanation] as [string, React.ReactNode]] : []),
                ]} />
                {r.documents.length > 0 && (
                  <div className="row" style={{ marginTop: 10 }}>
                    {r.documents.map((doc) => (
                      <a key={doc.id} className="chip" href={`/api/v1/documents/${doc.id}/content`} target="_blank" rel="noreferrer">
                        <Icon name="file" />{doc.filename}
                      </a>
                    ))}
                  </div>
                )}
                {r.review_reason && <p className="small muted" style={{ marginTop: 8 }}>{r.review_reason}</p>}
                {r.review_status === "pending" && (
                  <div className="row" style={{ marginTop: 12 }}>
                    <button className="btn primary" onClick={() => setReview({ rid: r.id, decision: "accept" })}><Icon name="check" />{t("verif.accept")}</button>
                    <button className="btn danger" onClick={() => setReview({ rid: r.id, decision: "reject" })}><Icon name="x" />{t("verif.reject")}</button>
                  </div>
                )}
              </div>
            ))}
          </div>
        )}
      </Card>
      {review && (
        <ReasonDialog title={review.decision === "accept" ? t("verif.accept") : t("verif.reject")} danger={review.decision === "reject"}
          onClose={() => setReview(null)}
          onConfirm={async (reason) => {
            await api(`/verification-responses/${review.rid}/review`, { body: { decision: review.decision, reason } })
            toast(t("common.done"))
            qc.invalidateQueries({ queryKey: ["verification", id] })
            if (d.request.case_id) qc.invalidateQueries({ queryKey: ["case", d.request.case_id] })
          }} />
      )}
    </>
  )
}

// ----------------------------------------------------------------- branch inbox

type BranchItem = {
  id: string; reference: string; status: string; due_at: string; overdue: boolean; reason_code: string
  customer: { external_id: string; display_name: string; display_name_ar: string | null; branch_code: string | null }
  requested_fields: string[]; requested_documents: string[]; instructions: string | null
}

export function BranchInboxPage() {
  const { t, locale, fmtDate } = useI18n()
  const [status, setStatus] = useState("open")
  const [open, setOpen] = useState<BranchItem | null>(null)
  const q = useQuery({ queryKey: ["branch-inbox", status], queryFn: () => api<BranchItem[]>(`/branch/inbox?status=${status}`) })
  return (
    <>
      <PageHead title={t("branch.title")} sub={t("branch.sub")} />
      <div className="filters">
        <label className="field">{t("common.status")}
          <select className="input" value={status} onChange={(e) => setStatus(e.target.value)}>
            {["open", "submitted", "accepted", "all"].map((s) => <option key={s} value={s}>{s === "all" ? t("common.all") : t(`status.${s}`)}</option>)}
          </select>
        </label>
      </div>
      {q.isLoading ? <Loading rows={5} /> : q.error ? <ErrorState error={q.error} onRetry={() => q.refetch()} /> : !q.data?.length ? (
        <Card><p className="muted">{t("common.empty")}</p></Card>
      ) : (
        <div className="grid g2">
          {q.data.map((v) => (
            <section key={v.id} className="card raised">
              <div className="card-head">
                <h3><code>{v.reference}</code></h3>
                <StatusChip value={v.status} />
                {v.overdue && <Chip tone="critical" icon="alert">{t("common.overdue")}</Chip>}
              </div>
              <p>{locale === "ar" && v.customer.display_name_ar ? v.customer.display_name_ar : v.customer.display_name}</p>
              <p className="small faint">{v.customer.external_id}{v.customer.branch_code ? ` · ${v.customer.branch_code}` : ""} · {t("common.due")} {fmtDate(v.due_at)}</p>
              <p className="small" style={{ marginTop: 8 }}>{v.requested_fields.map((f) => t(`field.${f}`)).join("، ")}</p>
              {v.instructions && <p className="small muted">{v.instructions}</p>}
              {v.status === "open" && (
                <button className="btn primary" style={{ marginTop: 12 }} onClick={() => setOpen(v)}><Icon name="checkCircle" />{t("branch.respond")}</button>
              )}
            </section>
          ))}
        </div>
      )}
      {open && <BranchRespondDialog item={open} onClose={() => setOpen(null)} />}
    </>
  )
}

function BranchRespondDialog({ item, onClose }: { item: BranchItem; onClose: () => void }) {
  const { t } = useI18n()
  const qc = useQueryClient()
  const [values, setValues] = useState<Record<string, string>>({})
  const [unavailable, setUnavailable] = useState<Record<string, string>>({})
  const [explanation, setExplanation] = useState("")
  const [docIds, setDocIds] = useState<string[]>([])
  const [err, setErr] = useState<unknown>(null)
  const upload = useMutation({
    mutationFn: async (file: File) => {
      const form = new FormData()
      form.append("file", file)
      form.append("purpose", "verification")
      form.append("verification_request_id", item.id)
      return api<{ id: string; filename: string }>("/documents", { form })
    },
    onSuccess: (d) => { setDocIds((x) => [...x, d.id]); toast(d.filename) },
    onError: (e) => toast(errorMessage(t, e), true),
  })
  const answered = item.requested_fields.every((f) => (values[f]?.trim() || unavailable[f]?.trim()))
  const docsNeeded = item.requested_documents.filter((d) => !d.startsWith("context_event:"))
  return (
    <Dialog title={`${t("branch.respond")} · ${item.reference}`} onClose={onClose} wide footer={
      <>
        <button className="btn ghost" onClick={onClose}>{t("common.cancel")}</button>
        <button className="btn primary" disabled={!answered} onClick={async () => {
          setErr(null)
          try {
            await api(`/branch/requests/${item.id}/respond`, {
              body: {
                field_values: Object.fromEntries(Object.entries(values).filter(([k, v]) => v.trim() && !unavailable[k])),
                unavailable: Object.fromEntries(Object.entries(unavailable).filter(([, v]) => v.trim())),
                explanation: explanation.trim() || null,
                document_ids: docIds,
              },
              headers: { "Idempotency-Key": newIdempotencyKey("resp") },
            })
            toast(t("branch.sent"))
            qc.invalidateQueries({ queryKey: ["branch-inbox"] })
            onClose()
          } catch (e) { setErr(e) }
        }}>{t("common.submit")}</button>
      </>
    }>
      <p className="muted small">{item.customer.display_name} · {item.customer.external_id}</p>
      {item.requested_fields.map((f) => (
        <div key={f} className="col" style={{ gap: 6 }}>
          <label className="field">{t(`field.${f}`)}
            <input className="input" value={values[f] ?? ""} disabled={!!unavailable[f]} maxLength={300}
              onChange={(e) => setValues((v) => ({ ...v, [f]: e.target.value }))} placeholder={t("branch.value")} />
          </label>
          <label className="check">
            <input type="checkbox" checked={f in unavailable} onChange={(e) => setUnavailable((u) => {
              const n = { ...u }
              if (e.target.checked) n[f] = ""
              else delete n[f]
              return n
            })} />
            {t("branch.not_available")}
          </label>
          {f in unavailable && (
            <input className="input" value={unavailable[f]} maxLength={500} placeholder={t("branch.why_unavailable")}
              onChange={(e) => setUnavailable((u) => ({ ...u, [f]: e.target.value }))} />
          )}
        </div>
      ))}
      {docsNeeded.length > 0 && (
        <label className="field">{t("branch.attach")} ({docsNeeded.join(", ")})
          <input className="input" type="file" accept=".pdf,.png,.jpg,.jpeg,.txt" onChange={(e) => { const f = e.target.files?.[0]; if (f) upload.mutate(f) }} />
          <span className="faint small">{docIds.length} {t("common.results")}</span>
        </label>
      )}
      <label className="field">{t("verif.explanation")}
        <textarea className="input" value={explanation} onChange={(e) => setExplanation(e.target.value)} maxLength={2000} />
      </label>
      {err !== null && <p className="form-error" role="alert"><Icon name="alert" />{errorMessage(t, err)}</p>}
    </Dialog>
  )
}
