import { useState } from "react"
import { useNavigate } from "react-router-dom"
import { DataTable } from "../components/DataTable"
import { Icon } from "../components/Icon"
import { PageHead, PriorityChip, RouteChip, ScoreBar } from "../components/ui"
import { useI18n } from "../i18n"

type Row = {
  id: string
  external_id: string
  entity_type: string
  display_name: string
  display_name_ar: string | null
  branch_code: string | null
  segment: string | null
  quality_score: number | null
  review_status: string | null
  latest_priority: string | null
  last_analyzed_at: string | null
  route: string | null
  risk_indicator_score: number | null
}

export function CustomersPage() {
  const { t, locale, fmtDate } = useI18n()
  const nav = useNavigate()
  const [q, setQ] = useState("")
  const [search, setSearch] = useState("")
  const [route, setRoute] = useState("")
  const [priority, setPriority] = useState("")
  const [entityType, setEntityType] = useState("")
  const name = (r: Row) => (locale === "ar" && r.display_name_ar ? r.display_name_ar : r.display_name)
  return (
    <>
      <PageHead title={t("cust.title")} />
      <form className="filters" onSubmit={(e) => { e.preventDefault(); setSearch(q.trim()) }}>
        <label className="field">{t("common.search")}
          <input className="input" value={q} onChange={(e) => setQ(e.target.value)} placeholder={t("cust.search")} maxLength={100} />
        </label>
        <label className="field">{t("cust.route")}
          <select className="input" value={route} onChange={(e) => setRoute(e.target.value)}>
            <option value="">{t("common.all")}</option>
            {["human_review", "verification_needed", "monitor"].map((r) => <option key={r} value={r}>{t(`route.${r}`)}</option>)}
          </select>
        </label>
        <label className="field">{t("common.priority")}
          <select className="input" value={priority} onChange={(e) => setPriority(e.target.value)}>
            <option value="">{t("common.all")}</option>
            {["urgent", "priority_review", "routine_review", "verification_needed", "monitor"].map((r) => <option key={r} value={r}>{t(`priority.${r}`)}</option>)}
          </select>
        </label>
        <label className="field">{t("cust.type")}
          <select className="input" value={entityType} onChange={(e) => setEntityType(e.target.value)}>
            <option value="">{t("common.all")}</option>
            <option value="individual">{t("cust.individual")}</option>
            <option value="business">{t("cust.business")}</option>
          </select>
        </label>
        <button className="btn"><Icon name="search" />{t("common.search")}</button>
      </form>
      <DataTable<Row>
        path="/customers"
        params={{ q: search, route, priority, entity_type: entityType }}
        defaultSort="-score"
        onRowClick={(r) => nav(`/customers/${r.id}`)}
        columns={[
          { key: "id", label: t("field.external_id"), sort: "external_id", render: (r) => <code>{r.external_id}</code>, width: "120px" },
          { key: "name", label: t("common.name"), sort: "name", render: (r) => (
            <span className="col" style={{ gap: 0 }}>
              <span>{name(r)}</span>
              <span className="faint small">{t(`cust.${r.entity_type}`)}{r.branch_code ? ` · ${r.branch_code}` : ""}</span>
            </span>
          ) },
          { key: "route", label: t("cust.route"), render: (r) => <RouteChip value={r.route} /> },
          { key: "priority", label: t("common.priority"), render: (r) => <PriorityChip value={r.latest_priority} /> },
          { key: "score", label: t("cust.risk_indicator_score"), sort: "score", render: (r) => <ScoreBar value={r.risk_indicator_score} /> },
          { key: "quality", label: t("cust.quality"), sort: "quality", render: (r) => <ScoreBar value={r.quality_score} tone="quality" /> },
          { key: "analyzed", label: t("cust.analyzed"), sort: "analyzed", render: (r) => <span className="small muted">{fmtDate(r.last_analyzed_at)}</span> },
        ]}
      />
    </>
  )
}
