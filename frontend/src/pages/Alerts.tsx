import { useQueryClient } from "@tanstack/react-query"
import { useState } from "react"
import { useNavigate } from "react-router-dom"
import { api, newIdempotencyKey } from "../api/client"
import { DataTable } from "../components/DataTable"
import { Icon } from "../components/Icon"
import { Chip, PageHead, PriorityChip, ReasonDialog, StatusChip, toast } from "../components/ui"
import { useI18n } from "../i18n"
import { useAuth } from "../lib/auth"

type Alert = {
  id: string
  customer_id: string
  customer_name: string
  customer_name_ar: string | null
  customer_external_id: string
  source: string
  mandatory: boolean
  category: string
  priority: string
  status: string
  title_key: string
  details: { codes?: string[]; next_action?: string; risk_indicator_score?: number }
  occurrences: number
  case_id: string | null
  created_at: string
}

export function AlertsPage() {
  const { t, locale, fmtDate, fmtNum } = useI18n()
  const { can } = useAuth()
  const nav = useNavigate()
  const qc = useQueryClient()
  const [status, setStatus] = useState("open")
  const [priority, setPriority] = useState("")
  const [category, setCategory] = useState("")
  const [unassigned, setUnassigned] = useState(false)
  const [selected, setSelected] = useState<Set<string>>(new Set())
  const [grouping, setGrouping] = useState(false)
  const [dismiss, setDismiss] = useState<Alert | null>(null)
  const name = (r: Alert) => (locale === "ar" && r.customer_name_ar ? r.customer_name_ar : r.customer_name)

  return (
    <>
      <PageHead title={t("alerts.title")} sub={t("alerts.sub")} actions={
        can("alerts.manage") && selected.size > 0 ? (
          <button className="btn primary" onClick={() => setGrouping(true)}>
            <Icon name="folder" />{t("alerts.group")} ({fmtNum(selected.size)} {t("alerts.selected")})
          </button>
        ) : undefined
      } />
      <div className="filters">
        <label className="field">{t("common.status")}
          <select className="input" value={status} onChange={(e) => setStatus(e.target.value)}>
            {["open", "in_case", "dismissed", "closed"].map((s) => <option key={s} value={s}>{t(`status.${s}`)}</option>)}
            <option value="all">{t("common.all")}</option>
          </select>
        </label>
        <label className="field">{t("common.priority")}
          <select className="input" value={priority} onChange={(e) => setPriority(e.target.value)}>
            <option value="">{t("common.all")}</option>
            {["urgent", "priority_review", "routine_review", "verification_needed"].map((s) => <option key={s} value={s}>{t(`priority.${s}`)}</option>)}
          </select>
        </label>
        <label className="field">{t("cases.categories")}
          <select className="input" value={category} onChange={(e) => setCategory(e.target.value)}>
            <option value="">{t("common.all")}</option>
            {["aml", "fraud", "tbml", "digital_asset", "identity", "data_quality", "compliance"].map((s) => <option key={s} value={s}>{t(`category.${s}`)}</option>)}
          </select>
        </label>
        <label className="check"><input type="checkbox" checked={unassigned} onChange={(e) => setUnassigned(e.target.checked)} />{t("alerts.unassigned_only")}</label>
      </div>
      <DataTable<Alert>
        path="/alerts"
        params={{ status, priority, category, unassigned }}
        defaultSort="priority"
        selectable={can("alerts.manage")}
        selected={selected}
        onSelect={setSelected}
        columns={[
          { key: "priority", label: t("common.priority"), render: (r) => <PriorityChip value={r.priority} /> },
          { key: "customer", label: t("common.customer"), render: (r) => (
            <button className="btn ghost sm" onClick={(e) => { e.stopPropagation(); nav(`/customers/${r.customer_id}`) }}>
              <span className="col" style={{ gap: 0, alignItems: "flex-start" }}>
                <span>{name(r)}</span><span className="faint small">{r.customer_external_id}</span>
              </span>
            </button>
          ) },
          { key: "category", label: t("cases.categories"), render: (r) => <Chip icon="flag">{t(`category.${r.category}`)}</Chip> },
          { key: "codes", label: t("common.details"), render: (r) => (
            <span className="col small" style={{ gap: 2 }}>
              {(r.details.codes ?? []).slice(0, 3).map((c) => <span key={c}>{t(`sig.${c}`)}</span>)}
              {(r.details.codes?.length ?? 0) > 3 && <span className="faint">+{(r.details.codes!.length - 3)}</span>}
            </span>
          ) },
          { key: "source", label: t("alerts.source"), render: (r) => (
            <span className="row">{r.source === "rasd" ? <Chip icon="activity">RASD</Chip> : <Chip tone="info" icon="inbox">{r.source}</Chip>}
              {r.mandatory && <Chip tone="critical" icon="alert">{t("alerts.mandatory")}</Chip>}</span>
          ) },
          { key: "occurrences", label: t("alerts.occurrences"), sort: "occurrences", render: (r) => <span className="mono">{r.occurrences}</span> },
          { key: "status", label: t("common.status"), render: (r) => <StatusChip value={r.status} /> },
          { key: "created", label: t("common.created"), sort: "created", render: (r) => <span className="small muted">{fmtDate(r.created_at)}</span> },
          { key: "actions", label: t("common.actions"), render: (r) => (
            <span className="row" onClick={(e) => e.stopPropagation()}>
              {r.case_id && <button className="btn sm" onClick={() => nav(`/cases/${r.case_id}`)}><Icon name="folder" />{t("common.open")}</button>}
              {can("alerts.manage") && r.status === "open" && !r.mandatory && (
                <button className="btn sm ghost" onClick={() => setDismiss(r)}><Icon name="x" />{t("alerts.dismiss")}</button>
              )}
            </span>
          ) },
        ]}
      />
      {grouping && (
        <ReasonDialog title={t("alerts.group")} onClose={() => setGrouping(false)} onConfirm={async (reason) => {
          const r = await api<{ case_id: string; reference: string }>("/alerts/group", {
            body: { alert_ids: [...selected], reason }, headers: { "Idempotency-Key": newIdempotencyKey("group") },
          })
          setSelected(new Set())
          qc.invalidateQueries({ queryKey: ["/alerts"] })
          toast(r.reference)
          nav(`/cases/${r.case_id}`)
        }}>
          <p className="muted small">{fmtNum(selected.size)} {t("alerts.selected")}. {t("alerts.group")}.</p>
        </ReasonDialog>
      )}
      {dismiss && (
        <ReasonDialog title={t("alerts.dismiss")} danger onClose={() => setDismiss(null)} onConfirm={async (reason) => {
          await api(`/alerts/${dismiss.id}/dismiss`, { body: { reason } })
          qc.invalidateQueries({ queryKey: ["/alerts"] })
          toast(t("common.done"))
        }} />
      )}
    </>
  )
}
