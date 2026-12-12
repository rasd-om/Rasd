import { useQuery } from "@tanstack/react-query"
import { Link } from "react-router-dom"
import { api } from "../api/client"
import { Icon } from "../components/Icon"
import { Card, ErrorState, Loading, PageHead, Stat } from "../components/ui"
import { useI18n } from "../i18n"

type Dash = {
  as_of: string
  analysis_as_of: string | null
  customers: number
  routes: Record<string, number>
  priorities: Record<string, number>
  cases_by_status: Record<string, number>
  cases_overdue: number
  my_open_cases: number
  alerts_open_by_priority: Record<string, number>
  alerts_by_category: Record<string, number>
  verification_open: number
  verification_overdue: number
  quality_open_by_severity: Record<string, number>
  last_analysis_at: string | null
  closed_last_30_days: Record<string, number>
  dataset: { version?: string; seed?: number; customers?: number; transactions?: number } | null
  is_synthetic: boolean
}

function Bars({ data, labelKey, tones }: { data: Record<string, number>; labelKey: string; tones?: Record<string, string> }) {
  const { t, fmtNum } = useI18n()
  const entries = Object.entries(data).sort((a, b) => b[1] - a[1])
  const max = Math.max(1, ...entries.map(([, v]) => v))
  if (!entries.length) return <p className="muted small">{t("common.empty")}</p>
  return (
    <div className="col" style={{ gap: 10 }}>
      {entries.map(([k, v]) => (
        <div key={k} className="col" style={{ gap: 4 }}>
          <div className="row small">
            <span>{t(`${labelKey}.${k}`)}</span>
            <span className="right mono">{fmtNum(v)}</span>
          </div>
          <span className="bar"><span style={{ width: `${(v / max) * 100}%`, background: tones?.[k] ? `var(--${tones[k]})` : "var(--accent)" }} /></span>
        </div>
      ))}
    </div>
  )
}

export function DashboardPage() {
  const { t, fmtNum, fmtDate } = useI18n()
  const q = useQuery({ queryKey: ["dashboard"], queryFn: () => api<Dash>("/dashboard"), refetchInterval: 60_000 })
  if (q.isLoading) return <Loading rows={8} />
  if (q.error) return <ErrorState error={q.error} onRetry={() => q.refetch()} />
  const d = q.data!
  const openCases = Object.entries(d.cases_by_status).filter(([k]) => k !== "closed").reduce((a, [, v]) => a + v, 0)
  const dqOpen = Object.values(d.quality_open_by_severity).reduce((a, b) => a + b, 0)
  const alertsOpen = Object.values(d.alerts_open_by_priority).reduce((a, b) => a + b, 0)
  return (
    <>
      <PageHead title={t("dash.title")} sub={t("dash.subtitle")} actions={
        <span className="chip muted"><Icon name="clock" />{t("dash.analysis_as_of")} {fmtDate(d.analysis_as_of)}</span>
      } />
      <div className="grid g4">
        <Stat label={t("dash.customers")} value={fmtNum(d.customers)} hint={`${t("dash.last_analysis")}: ${fmtDate(d.last_analysis_at, true)}`} />
        <Stat label={t("dash.human_review")} value={fmtNum(d.routes.human_review ?? 0)} tone="critical" />
        <Stat label={t("dash.verification")} value={fmtNum(d.routes.verification_needed ?? 0)} tone="warning" />
        <Stat label={t("dash.monitor")} value={fmtNum(d.routes.monitor ?? 0)} />
      </div>
      <div className="grid g4">
        <Link to="/cases" style={{ textDecoration: "none" }}><Stat label={t("dash.open_cases")} value={fmtNum(openCases)} hint={`${t("dash.my_cases")}: ${fmtNum(d.my_open_cases)}`} /></Link>
        <Link to="/cases?overdue=1" style={{ textDecoration: "none" }}><Stat label={t("dash.overdue_cases")} value={fmtNum(d.cases_overdue)} tone={d.cases_overdue ? "critical" : undefined} /></Link>
        <Link to="/alerts" style={{ textDecoration: "none" }}><Stat label={t("dash.alerts_open")} value={fmtNum(alertsOpen)} /></Link>
        <Link to="/quality" style={{ textDecoration: "none" }}><Stat label={t("dash.quality_open")} value={fmtNum(dqOpen)} hint={`${t("severity.high")}: ${fmtNum(d.quality_open_by_severity.high ?? 0)}`} /></Link>
      </div>
      <div className="grid g3">
        <Card title={t("dash.routes")}>
          <Bars data={d.routes} labelKey="route" tones={{ human_review: "critical", verification_needed: "warning", monitor: "accent" }} />
          <p className="faint small" style={{ marginTop: 12 }}>{t("cust.score_note")}</p>
        </Card>
        <Card title={t("dash.cases_by_status")}><Bars data={d.cases_by_status} labelKey="status" /></Card>
        <Card title={t("dash.alerts_by_category")}><Bars data={d.alerts_by_category} labelKey="category" /></Card>
      </div>
      <div className="grid g2">
        <Card title={t("dash.verif_open")}>
          <div className="row" style={{ gap: 24 }}>
            <Stat label={t("common.open")} value={fmtNum(d.verification_open)} />
            <Stat label={t("dash.verif_overdue")} value={fmtNum(d.verification_overdue)} tone={d.verification_overdue ? "critical" : undefined} />
          </div>
        </Card>
        {d.dataset && (
          <Card title={t("dash.dataset")} meta={d.dataset.version}>
            <dl className="kv">
              <dt>{t("common.customer")}</dt><dd className="mono">{fmtNum(d.dataset.customers ?? 0)}</dd>
              <dt>{t("cust.tab_transactions")}</dt><dd className="mono">{fmtNum(d.dataset.transactions ?? 0)}</dd>
              <dt>seed</dt><dd className="mono">{d.dataset.seed}</dd>
            </dl>
          </Card>
        )}
      </div>
    </>
  )
}
