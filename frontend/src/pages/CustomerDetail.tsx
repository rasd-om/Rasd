import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query"
import { useState } from "react"
import { useNavigate, useParams, useSearchParams } from "react-router-dom"
import { api } from "../api/client"
import { BehaviorChart, type Month } from "../components/BehaviorChart"
import { DataTable } from "../components/DataTable"
import { RelationshipGraph, type GEdge, type GNode } from "../components/Graph"
import { Icon } from "../components/Icon"
import { AgentCard, type AgentResult, type Evidence } from "../components/Signals"
import { Card, Chip, Dialog, ErrorState, KV, Loading, PageHead, PriorityChip, ReasonDialog, RouteChip, ScoreBar, SeverityChip, StatusChip, Tabs, toast } from "../components/ui"
import { useI18n } from "../i18n"
import { useAuth } from "../lib/auth"
import { VerificationRequestDialog } from "./Verifications"

type Detail = {
  customer: Record<string, unknown> & { id: string; external_id: string; display_name: string; display_name_ar: string | null; entity_type: string; branch_code: string | null; segment: string | null; quality_score: number | null; review_status: string | null; latest_priority: string | null; onboarding_at: string; current_profile_version: number | null; last_analyzed_at: string | null }
  profile: (Record<string, unknown> & { version: number; verification_status: string; registration_number_masked: string | null; field_provenance: Record<string, unknown> }) | null
  assessment: (Record<string, unknown> & { route: string; risk_indicator_score: number; data_quality_score: number; evidence_sufficiency: string; recommended_next_action: string; rationale: { code: string; agent: string; contribution: number; direction?: string }[]; contradictions: unknown[]; degraded_agents: string[]; policy_version: number; created_at: string }) | null
  agent_results: AgentResult[]
  accounts: { id: string; external_id: string; currency: string; product: string; status: string; branch_code: string | null; opened_at: string }[]
  alerts: { id: string; category: string; priority: string; status: string; title_key: string; created_at: string; occurrences: number }[]
  cases: { id: string; reference: string; status: string; priority: string; opened_at: string; outcome: string | null }[]
  quality_issues: { id: string; field: string | null; issue_type: string; severity: string; status: string; record_type: string }[]
  context_events: { id: string; event_type: string; occurred_at: string; amount_base: number | null; one_off: boolean; description: string | null; verification_status: string }[]
  identity_candidates: { id: string; match_kind: string; score: number | null; status: string; customer_a_id: string; customer_b_id: string | null }[]
}

const PROFILE_FIELDS = ["name_en", "name_ar", "occupation", "industry", "expected_monthly_volume", "expected_activity", "income_range", "source_of_funds", "residency", "id_document_expiry"]

export function CustomerDetailPage() {
  const { id = "" } = useParams()
  const { t, locale, fmtDate, fmtMoney, fmtNum } = useI18n()
  const { can } = useAuth()
  const nav = useNavigate()
  const qc = useQueryClient()
  const [sp, setSp] = useSearchParams()
  const tab = sp.get("tab") ?? "overview"
  const [reveal, setReveal] = useState(false)
  const [revealed, setRevealed] = useState<string | null>(null)
  const [verifyOpen, setVerifyOpen] = useState(false)

  const q = useQuery({ queryKey: ["customer", id], queryFn: () => api<Detail>(`/customers/${id}`) })
  const reanalyze = useMutation({
    mutationFn: () => api<{ job_id: string }>(`/customers/${id}/analyze`, { method: "POST" }),
    onSuccess: () => { toast(t("cust.reanalyze_done")); qc.invalidateQueries({ queryKey: ["customer", id] }) },
  })

  if (q.isLoading) return <Loading rows={8} />
  if (q.error) return <ErrorState error={q.error} onRetry={() => q.refetch()} />
  const d = q.data!
  const c = d.customer
  const name = locale === "ar" && c.display_name_ar ? c.display_name_ar : c.display_name
  const a = d.assessment
  const tabs = [
    { id: "overview", label: t("cust.tab_overview") },
    { id: "analysis", label: t("cust.tab_analysis") },
    { id: "graph", label: t("cust.tab_graph") },
    { id: "behavior", label: t("cust.tab_behavior") },
    { id: "trade", label: t("cust.tab_trade") },
    { id: "assets", label: t("cust.tab_assets") },
    { id: "history", label: t("cust.tab_history") },
  ].filter((x) => {
    if (x.id === "graph") return can("graph.read")
    if (x.id === "behavior") return can("behavior.read")
    if (x.id === "trade") return can("trade.read")
    if (x.id === "assets") return can("assets.read")
    return true
  })

  return (
    <>
      <PageHead
        title={name}
        sub={`${c.external_id} · ${t(`cust.${c.entity_type}`)}${c.branch_code ? ` · ${c.branch_code}` : ""}`}
        actions={<>
          {can("customers.request_update") && <button className="btn" onClick={() => setVerifyOpen(true)}><Icon name="id" />{t("cust.request_update")}</button>}
          {can("analysis.run") && <button className="btn" disabled={reanalyze.isPending} onClick={() => reanalyze.mutate()}><Icon name="refresh" />{t("cust.reanalyze")}</button>}
        </>}
      />
      <div className="row">
        <RouteChip value={a?.route} />
        <PriorityChip value={c.latest_priority} />
        {a && <Chip icon="gauge">{t("cust.risk_indicator_score")}: {fmtNum(a.risk_indicator_score, 0)}</Chip>}
        <Chip icon="database">{t("cust.quality")}: {fmtNum(c.quality_score, 0)}</Chip>
        {a?.degraded_agents?.length ? <Chip tone="warning" icon="alert">{t("cust.degraded")}: {a.degraded_agents.map((x) => t(`agent.${x}`)).join("، ")}</Chip> : null}
      </div>

      <Tabs tabs={tabs} value={tab} onChange={(x) => setSp({ tab: x }, { replace: true })} />

      {tab === "overview" && (
        <div className="grid g2">
          <Card title={t("cust.profile")} meta={d.profile ? `v${d.profile.version}` : undefined} actions={d.profile && <StatusChip value={d.profile.verification_status} />}>
            {!d.profile ? <p className="muted">{t("sig.identity.profile_missing")}</p> : (
              <>
                <KV items={[
                  ...PROFILE_FIELDS.filter((f) => d.profile![f] !== null && d.profile![f] !== undefined).map((f) => [
                    t(`field.${f}`),
                    f === "expected_monthly_volume" ? fmtMoney(Number(d.profile![f])) : f === "id_document_expiry" ? fmtDate(String(d.profile![f])) : String(d.profile![f]),
                  ] as [string, string]),
                  [t("field.registration_number"), (
                    <span className="row" key="reg">
                      <code>{revealed ?? d.profile.registration_number_masked ?? "—"}</code>
                      {can("pii.reveal") && d.profile.registration_number_masked && !revealed && (
                        <button className="btn sm ghost" onClick={() => setReveal(true)}><Icon name="eye" />{t("cust.reveal")}</button>
                      )}
                    </span>
                  )],
                  [t("field.last_verified_at"), fmtDate(d.profile.last_verified_at as string, true)],
                  [t("field.onboarding_at"), fmtDate(c.onboarding_at)],
                ]} />
              </>
            )}
          </Card>
          <div className="col">
            <Card title={t("cust.assessment")} meta={a ? `${t("pol.engine")} v${a.policy_version} · ${fmtDate(a.created_at, true)}` : undefined}>
              {!a ? <p className="muted">{t("cust.no_assessment")}</p> : (
                <KV items={[
                  [t("cust.risk_indicator_score"), <ScoreBar key="s" value={a.risk_indicator_score} />],
                  [t("cust.quality_score"), <ScoreBar key="q" value={a.data_quality_score} tone="quality" />],
                  [t("cust.sufficiency"), t(`status.${a.evidence_sufficiency}`)],
                  [t("cust.next_action"), <Chip key="n" icon="chevron">{t(`next.${a.recommended_next_action}`)}</Chip>],
                ]} />
              )}
              <p className="faint small" style={{ marginTop: 10 }}>{t("cust.score_note")}</p>
            </Card>
            <Card title={t("cust.accounts")}>
              {!d.accounts.length ? <p className="muted small">{t("common.empty")}</p> : (
                <div className="table-wrap"><table className="table"><tbody>
                  {d.accounts.map((ac) => (
                    <tr key={ac.id}><td><code>{ac.external_id}</code></td><td>{ac.product}</td><td>{ac.currency}</td>
                      <td><StatusChip value={ac.status} /></td><td className="small muted">{fmtDate(ac.opened_at)}</td></tr>
                  ))}
                </tbody></table></div>
              )}
            </Card>
          </div>
          <Card title={t("cust.quality_issues")}>
            {!d.quality_issues.length ? <p className="muted small">{t("common.empty")}</p> : (
              <div className="list">
                {d.quality_issues.map((i) => (
                  <div key={i.id} className="list-item">
                    <SeverityChip value={i.severity} />
                    <span className="col" style={{ gap: 2 }}>
                      <span>{t(`issue.${i.issue_type}`)}{i.field ? ` · ${t(`field.${i.field}`)}` : ""}</span>
                      <span className="faint small">{i.record_type}</span>
                    </span>
                    <span className="right"><StatusChip value={i.status === "assigned" ? "assigned_issue" : i.status} /></span>
                  </div>
                ))}
              </div>
            )}
          </Card>
          <Card title={t("cases.title")}>
            {!d.cases.length ? <p className="muted small">{t("common.empty")}</p> : (
              <div className="list">
                {d.cases.map((cs) => (
                  <button key={cs.id} className="list-item" style={{ cursor: "pointer", color: "inherit", font: "inherit", textAlign: "start" }} onClick={() => nav(`/cases/${cs.id}`)}>
                    <Icon name="folder" />
                    <span className="col" style={{ gap: 2 }}><code>{cs.reference}</code><span className="faint small">{fmtDate(cs.opened_at)}</span></span>
                    <span className="right row"><PriorityChip value={cs.priority} /><StatusChip value={cs.status} /></span>
                  </button>
                ))}
              </div>
            )}
          </Card>
        </div>
      )}

      {tab === "analysis" && <AnalysisTab customerId={id} results={d.agent_results} assessment={a} contextEvents={d.context_events} candidates={d.identity_candidates} />}
      {tab === "graph" && <GraphTab customerId={id} />}
      {tab === "behavior" && <BehaviorTab customerId={id} />}
      {tab === "trade" && <TradeTab customerId={id} />}
      {tab === "assets" && <AssetsTab customerId={id} />}
      {tab === "history" && <HistoryTab customerId={id} />}

      {reveal && (
        <ReasonDialog title={t("cust.reveal_title")} danger onClose={() => setReveal(false)} onConfirm={async (reason) => {
          const r = await api<{ value: string }>(`/customers/${id}/reveal`, { body: { field: "registration_number", reason } })
          setRevealed(r.value)
        }}>
          <p className="muted small"><Icon name="info" size={13} /> {t("common.reason_hint")}</p>
        </ReasonDialog>
      )}
      {verifyOpen && <VerificationRequestDialog customerId={id} onClose={() => setVerifyOpen(false)} />}
    </>
  )
}

function useEvidence(ids: string[]) {
  return useQuery({
    queryKey: ["evidence", ids.slice().sort()],
    queryFn: async () => {
      if (!ids.length) return {} as Record<string, Evidence>
      const rows = await api<Evidence[]>("/evidence/batch", { body: ids.slice(0, 200) })
      return Object.fromEntries(rows.map((r) => [r.id, r]))
    },
    enabled: ids.length > 0,
  })
}

function AnalysisTab({ customerId, results, assessment, contextEvents, candidates }: {
  customerId: string
  results: AgentResult[]
  assessment: Detail["assessment"]
  contextEvents: Detail["context_events"]
  candidates: Detail["identity_candidates"]
}) {
  const { t, fmtDate, fmtMoney, fmtNum } = useI18n()
  const { can } = useAuth()
  const qc = useQueryClient()
  const [verify, setVerify] = useState<Detail["context_events"][number] | null>(null)
  const ids = [...new Set(results.flatMap((r) => [...(r.evidence_ids ?? []), ...(r.counterevidence_ids ?? [])]))]
  const ev = useEvidence(ids)
  return (
    <div className="col">
      {assessment && assessment.rationale?.length > 0 && (
        <Card title={t("cust.rationale")}>
          <div className="col" style={{ gap: 6 }}>
            {assessment.rationale.map((r, i) => (
              <div key={i} className="row small">
                <Icon name={r.direction === "opposing" ? "checkCircle" : "chevron"} size={14} />
                <span>{t(`sig.${r.code}`)}</span>
                <span className="faint">{t(`agent.${r.agent}`)}</span>
                <span className="right mono">{r.direction === "opposing" ? "—" : `+${fmtNum(r.contribution, 2)}`}</span>
              </div>
            ))}
          </div>
          {assessment.contradictions?.length > 0 && (
            <p className="small" style={{ marginTop: 10, color: "var(--warning)" }}>
              <Icon name="alert" size={13} /> {t("cust.contradictions")}: {assessment.contradictions.length}
            </p>
          )}
        </Card>
      )}
      {results.map((r) => <AgentCard key={r.agent} result={r} evidence={ev.data ?? {}} />)}
      {contextEvents.length > 0 && (
        <Card title={t("cust.context_events")}>
          <div className="list">
            {contextEvents.map((e) => (
              <div key={e.id} className="list-item">
                <Icon name="info" />
                <span className="col" style={{ gap: 2 }}>
                  <span>{e.event_type.replace(/_/g, " ")}{e.amount_base ? ` · ${fmtMoney(e.amount_base)}` : ""}</span>
                  <span className="faint small">{fmtDate(e.occurred_at)} · {e.one_off ? t("common.yes") : t("common.no")} · {e.description ?? ""}</span>
                </span>
                <span className="right row">
                  <StatusChip value={e.verification_status} />
                  {can("context.verify") && e.verification_status === "unverified" && (
                    <button className="btn sm" onClick={() => setVerify(e)}><Icon name="checkCircle" />{t("beh.verify_context")}</button>
                  )}
                </span>
              </div>
            ))}
          </div>
        </Card>
      )}
      {candidates.length > 0 && (
        <Card title={t("cust.identity_candidates")}>
          <div className="list">
            {candidates.map((cd) => (
              <div key={cd.id} className="list-item">
                <Icon name="id" />
                <span>{t(`match.${cd.match_kind}`)}</span>
                <span className="mono small">{cd.score != null ? fmtNum(cd.score, 2) : "—"}</span>
                <span className="right"><StatusChip value={cd.status} /></span>
              </div>
            ))}
          </div>
        </Card>
      )}
      {verify && (
        <ReasonDialog title={t("beh.verify_context")} onClose={() => setVerify(null)} onConfirm={async (reason) => {
          await api(`/context-events/${verify.id}/verify`, { body: { decision: "verified", reason } })
          toast(t("common.done"))
          qc.invalidateQueries({ queryKey: ["customer", customerId] })
        }}>
          <p className="muted small">{verify.event_type.replace(/_/g, " ")} · {fmtDate(verify.occurred_at)}</p>
        </ReasonDialog>
      )}
    </div>
  )
}

function GraphTab({ customerId }: { customerId: string }) {
  const { t } = useI18n()
  const nav = useNavigate()
  const q = useQuery({ queryKey: ["graph", customerId], queryFn: () => api<{ nodes: GNode[]; edges: GEdge[]; truncated: boolean }>(`/customers/${customerId}/graph`) })
  if (q.isLoading) return <Loading />
  if (q.error) return <ErrorState error={q.error} onRetry={() => q.refetch()} />
  return (
    <Card title={t("graph.title")}>
      <RelationshipGraph nodes={q.data!.nodes} edges={q.data!.edges} truncated={q.data!.truncated} onOpenCustomer={(cid) => nav(`/customers/${cid}`)} />
    </Card>
  )
}

function BehaviorTab({ customerId }: { customerId: string }) {
  const { t, fmtDate, fmtMoney, fmtNum } = useI18n()
  const q = useQuery({
    queryKey: ["behavior", customerId],
    queryFn: () => api<{ months: Month[]; snapshots: Record<string, unknown>[]; context_events: unknown[]; agent_result: AgentResult | null; declared_monthly_volume: number | null }>(`/customers/${customerId}/behavior`),
  })
  const ev = useEvidence(q.data?.agent_result ? [...(q.data.agent_result.evidence_ids ?? []), ...(q.data.agent_result.counterevidence_ids ?? [])] : [])
  if (q.isLoading) return <Loading />
  if (q.error) return <ErrorState error={q.error} onRetry={() => q.refetch()} />
  const d = q.data!
  return (
    <div className="col">
      <Card title={t("beh.title")}>
        <BehaviorChart months={d.months} declared={d.declared_monthly_volume} />
      </Card>
      {d.agent_result && <AgentCard result={d.agent_result} evidence={ev.data ?? {}} />}
      {d.snapshots.length > 0 && (
        <Card title={t("beh.baselines")}>
          <div className="table-wrap"><table className="table">
            <thead><tr><th>{t("common.version")}</th><th>{t("beh.title")}</th><th>{t("common.status")}</th><th>{t("common.date")}</th></tr></thead>
            <tbody>
              {d.snapshots.map((s) => (
                <tr key={String(s.id)}>
                  <td className="mono">v{String(s.baseline_version)}</td>
                  <td>{fmtMoney(Number((s.baseline as Record<string, unknown>)?.monthly_credit_median ?? 0))}</td>
                  <td><StatusChip value={String(s.status)} /></td>
                  <td className="small muted">{fmtDate(String(s.created_at))}</td>
                </tr>
              ))}
            </tbody>
          </table></div>
        </Card>
      )}
      <Card title={t("cust.tab_transactions")}>
        <TransactionsTable customerId={customerId} />
      </Card>
      <p className="faint small">{fmtNum(d.months.length)} {t("common.results")}</p>
    </div>
  )
}

function TransactionsTable({ customerId }: { customerId: string }) {
  const { t, fmtDate, fmtMoney } = useI18n()
  type Tx = { id: string; booked_at: string; direction: string; amount: number; currency: string; amount_base: number; channel: string; counterparty_name: string | null; description: string | null; reversal_of: string | null }
  return (
    <DataTable<Tx>
      path={`/customers/${customerId}/transactions`}
      defaultSort="-booked"
      pageSize={15}
      columns={[
        { key: "date", label: t("common.date"), sort: "booked", render: (r) => <span className="small">{fmtDate(r.booked_at, true)}</span> },
        { key: "dir", label: t("common.type"), render: (r) => <Chip icon={r.direction === "credit" ? "download" : "upload"}>{r.direction === "credit" ? t("beh.credits") : t("beh.debits")}</Chip> },
        { key: "amount", label: t("common.amount"), sort: "amount", render: (r) => <span className="mono">{fmtMoney(r.amount, r.currency)}</span> },
        { key: "cp", label: t("trade.counterparty"), render: (r) => r.counterparty_name ?? "—" },
        { key: "channel", label: t("common.channel"), render: (r) => <span className="small muted">{t(`channel.${r.channel}`)}</span> },
      ]}
    />
  )
}

function TradeTab({ customerId }: { customerId: string }) {
  const { t, fmtDate, fmtMoney, fmtNum } = useI18n()
  type TR = Record<string, unknown> & { id: string; invoice_ref: string | null; shipment_ref: string | null; invoice_date: string | null; declared_amount_base: number; goods_category: string | null; quantity: number | null; unit: string | null; document_status: string; reconciliation_status: string; counterparty_name: string | null; payments: { match_type: string; transaction: Record<string, unknown> }[] }
  const q = useQuery({ queryKey: ["trade", customerId], queryFn: () => api<TR[]>(`/customers/${customerId}/trade`) })
  if (q.isLoading) return <Loading />
  if (q.error) return <ErrorState error={q.error} onRetry={() => q.refetch()} />
  if (!q.data!.length) return <Card><p className="muted">{t("common.empty")}</p></Card>
  return (
    <Card title={t("trade.title")} meta={`${fmtNum(q.data!.length)} ${t("common.results")}`}>
      <div className="table-wrap"><table className="table">
        <thead><tr>
          <th>{t("trade.invoice")}</th><th>{t("common.date")}</th><th>{t("trade.goods")}</th><th>{t("trade.declared")}</th>
          <th>{t("trade.counterparty")}</th><th>{t("trade.documents")}</th><th>{t("trade.reconciliation")}</th><th>{t("trade.payments")}</th>
        </tr></thead>
        <tbody>
          {q.data!.map((r) => (
            <tr key={r.id}>
              <td><code>{r.invoice_ref ?? "—"}</code></td>
              <td className="small muted">{fmtDate(r.invoice_date)}</td>
              <td>{r.goods_category ?? "—"}{r.quantity ? <span className="faint small"> · {fmtNum(r.quantity)} {r.unit}</span> : null}</td>
              <td className="mono">{fmtMoney(r.declared_amount_base)}</td>
              <td>{r.counterparty_name ?? "—"}</td>
              <td><StatusChip value={r.document_status} /></td>
              <td><StatusChip value={r.reconciliation_status} /></td>
              <td>{r.payments.length ? r.payments.map((p, i) => <Chip key={i} icon="check">{p.match_type}</Chip>) : <span className="faint">—</span>}</td>
            </tr>
          ))}
        </tbody>
      </table></div>
    </Card>
  )
}

function AssetsTab({ customerId }: { customerId: string }) {
  const { t, fmtDate, fmtMoney } = useI18n()
  type AE = { id: string; provider_name: string | null; provider_licensed: boolean | null; event_type: string; asset_symbol: string | null; amount_base: number | null; occurred_at: string; provenance_status: string; verification_status: string }
  const q = useQuery({ queryKey: ["assets", customerId], queryFn: () => api<AE[]>(`/customers/${customerId}/assets`) })
  if (q.isLoading) return <Loading />
  if (q.error) return <ErrorState error={q.error} onRetry={() => q.refetch()} />
  if (!q.data!.length) return <Card><p className="muted">{t("common.empty")}</p></Card>
  return (
    <Card title={t("assets.title")}>
      <div className="table-wrap"><table className="table">
        <thead><tr><th>{t("common.date")}</th><th>{t("assets.event")}</th><th>{t("common.amount")}</th><th>{t("assets.provider")}</th><th>{t("assets.provenance")}</th><th>{t("field.verification_status")}</th></tr></thead>
        <tbody>
          {q.data!.map((e) => (
            <tr key={e.id}>
              <td className="small muted">{fmtDate(e.occurred_at)}</td>
              <td>{e.event_type}{e.asset_symbol ? <span className="faint"> · {e.asset_symbol}</span> : null}</td>
              <td className="mono">{fmtMoney(e.amount_base)}</td>
              <td>{e.provider_name ?? "—"} {e.provider_licensed === false && <Chip tone="warning" icon="alert">{t("assets.licensed")}: {t("common.no")}</Chip>}</td>
              <td><StatusChip value={e.provenance_status} /></td>
              <td><StatusChip value={e.verification_status} /></td>
            </tr>
          ))}
        </tbody>
      </table></div>
    </Card>
  )
}

function HistoryTab({ customerId }: { customerId: string }) {
  const { t, fmtDate, fmtMoney } = useI18n()
  const [open, setOpen] = useState<Record<string, unknown> | null>(null)
  const q = useQuery({ queryKey: ["profiles", customerId], queryFn: () => api<Record<string, unknown>[]>(`/customers/${customerId}/profile-versions`) })
  if (q.isLoading) return <Loading />
  if (q.error) return <ErrorState error={q.error} onRetry={() => q.refetch()} />
  return (
    <Card title={t("cust.tab_history")}>
      <div className="timeline">
        {q.data!.map((p) => (
          <div key={String(p.id)} className="tl-item">
            <div className="row">
              <strong>v{String(p.version)}</strong>
              <StatusChip value={String(p.verification_status)} />
              <span className="faint small">{fmtDate(String(p.effective_from), true)} → {p.effective_to ? fmtDate(String(p.effective_to), true) : t("status.active")}</span>
              <button className="btn sm ghost right" onClick={() => setOpen(p)}><Icon name="eye" />{t("common.view")}</button>
            </div>
            {p.change_reason ? <p className="small muted">{String(p.change_reason)}</p> : null}
          </div>
        ))}
      </div>
      {open && (
        <Dialog title={`${t("cust.profile")} v${String(open.version)}`} onClose={() => setOpen(null)} wide>
          <KV items={PROFILE_FIELDS.filter((f) => open[f] !== null && open[f] !== undefined).map((f) => [
            t(`field.${f}`),
            f === "expected_monthly_volume" ? fmtMoney(Number(open[f])) : String(open[f]),
          ])} />
          <details>
            <summary className="muted small">{t("common.source")}</summary>
            <pre className="mono small" style={{ overflowX: "auto", direction: "ltr" }}>{JSON.stringify(open.field_provenance, null, 2)}</pre>
          </details>
        </Dialog>
      )}
    </Card>
  )
}
