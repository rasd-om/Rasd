import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query"
import { useState } from "react"
import { Link, useNavigate, useParams } from "react-router-dom"
import { api } from "../api/client"
import { Icon } from "../components/Icon"
import { AgentCard, EvidenceList, type AgentResult, type Evidence } from "../components/Signals"
import { Card, Chip, ErrorState, KV, Loading, PageHead, PriorityChip, ReasonDialog, RouteChip, ScoreBar, StatusChip, Tabs, toast } from "../components/ui"
import { useI18n } from "../i18n"
import { useAuth } from "../lib/auth"
import { TransitionDialog, useCaseActions } from "./Cases"
import { VerificationRequestDialog } from "./Verifications"

type CaseDetail = {
  case: Record<string, unknown> & {
    id: string; reference: string; status: string; priority: string; categories: string[]; opened_at: string; sla_due_at: string
    outcome: string | null; proposed_outcome: string | null; owner_id: string | null; owner_name: string | null; customer_id: string
    lock_version: number; overdue: boolean; human_seconds: number; external_wait_seconds: number; machine_seconds: number
    closed_at: string | null; decision_reason: string | null; committee_required: boolean
  }
  customer: { id: string; external_id: string; display_name: string; display_name_ar: string | null; entity_type: string; branch_code: string | null; quality_score: number | null; review_status: string | null }
  assessment: (Record<string, unknown> & { route: string; risk_indicator_score: number; data_quality_score: number; evidence_sufficiency: string; recommended_next_action: string; policy_version: number; rationale: { code: string; agent: string; contribution: number; direction?: string }[] }) | null
  agent_results: AgentResult[]
  evidence: Evidence[]
  alerts: { id: string; category: string; priority: string; title_key: string; occurrences: number }[]
  events: { id: string; event_type: string; from_status: string | null; to_status: string | null; actor_name: string | null; reason: string | null; created_at: string; data: Record<string, unknown> }[]
  notes: { id: string; body: string; author_name: string | null; confidential: boolean; created_at: string }[]
  tasks: { id: string; title: string; status: string; assignee_name: string | null; due_at: string | null }[]
  assignments: { id: string; user_name: string | null; assignment_role: string }[]
  committee_decisions: { id: string; member_name: string | null; decision: string; reason: string; created_at: string }[]
  verification_requests: { id: string; reference: string; status: string; due_at: string; requested_fields: string[] }[]
  reports: { id: string; reference: string; kind: string; status: string; current_version: number }[]
  allowed_actions: string[]
  outcomes: string[]
}

function hours(sec: number): string {
  return `${(sec / 3600).toFixed(1)} h`
}

export function CaseWorkspacePage() {
  const { id = "" } = useParams()
  const { t, locale, fmtDate } = useI18n()
  const { can, me } = useAuth()
  const nav = useNavigate()
  const qc = useQueryClient()
  const invalidate = useCaseActions(id)
  const [tab, setTab] = useState("analysis")
  const [action, setAction] = useState<string | null>(null)
  const [note, setNote] = useState("")
  const [taskTitle, setTaskTitle] = useState("")
  const [verifyOpen, setVerifyOpen] = useState(false)
  const [decide, setDecide] = useState<string | null>(null)

  const q = useQuery({ queryKey: ["case", id], queryFn: () => api<CaseDetail>(`/cases/${id}`) })
  const addNote = useMutation({
    mutationFn: () => api(`/cases/${id}/notes`, { body: { body: note.trim(), confidential: false } }),
    onSuccess: () => { setNote(""); invalidate() },
  })
  const addTask = useMutation({
    mutationFn: () => api(`/cases/${id}/tasks`, { body: { title: taskTitle.trim() } }),
    onSuccess: () => { setTaskTitle(""); invalidate() },
  })
  const draftReport = useMutation({
    mutationFn: (kind: string) => api<{ id: string }>("/reports", { body: { case_id: id, kind } }),
    onSuccess: (r) => nav(`/reports/${r.id}`),
    onError: (e) => toast(String(e), true),
  })

  if (q.isLoading) return <Loading rows={8} />
  if (q.error) return <ErrorState error={q.error} onRetry={() => q.refetch()} />
  const d = q.data!
  const c = d.case
  const evidence = Object.fromEntries(d.evidence.map((e) => [e.id, e]))
  const custName = locale === "ar" && d.customer.display_name_ar ? d.customer.display_name_ar : d.customer.display_name
  const myVote = d.committee_decisions.find((x) => x.member_name && me && x.member_name === me.display_name)

  return (
    <>
      <PageHead
        title={c.reference}
        sub={`${custName} · ${d.customer.external_id}`}
        actions={<>
          {d.allowed_actions.filter((a) => a !== "committee_decide" && a !== "request_verification").map((a) => (
            <button key={a} className={`btn ${a.includes("approve") ? "primary" : ""}`} onClick={() => setAction(a)}>{t(`action.${a}`)}</button>
          ))}
          {d.allowed_actions.includes("request_verification") && (
            <button className="btn" onClick={() => setVerifyOpen(true)}><Icon name="id" />{t("action.request_verification")}</button>
          )}
          {d.allowed_actions.includes("committee_decide") && !myVote && (
            <button className="btn primary" onClick={() => setDecide("committee")}><Icon name="gavel" />{t("action.committee_decide")}</button>
          )}
          {can("reports.draft") && c.owner_id === me?.id && c.status !== "closed" && (
            <button className="btn" onClick={() => draftReport.mutate("str_draft")}><Icon name="file" />{t("cases.draft_report")}</button>
          )}
        </>}
      />
      <div className="row">
        <StatusChip value={c.status} />
        <PriorityChip value={c.priority} />
        {d.assessment && <RouteChip value={d.assessment.route} />}
        <Chip icon="clock" tone={c.overdue ? "critical" : "muted"}>{t("cases.sla")}: {fmtDate(c.sla_due_at, true)}</Chip>
        {c.owner_name && <Chip icon="user">{c.owner_name}</Chip>}
        {c.outcome && <Chip tone="ok" icon="check">{t(`outcome.${c.outcome}`)}</Chip>}
        {c.proposed_outcome && !c.outcome && <Chip tone="warning" icon="clock">{t("cases.proposed_outcome")}: {t(`outcome.${c.proposed_outcome}`)}</Chip>}
        <Link to={`/customers/${d.customer.id}`} className="btn sm right"><Icon name="users" />{t("common.customer")}</Link>
      </div>
      {!d.allowed_actions.length && c.status !== "closed" && <p className="muted small">{t("cases.no_actions")}</p>}

      <Tabs value={tab} onChange={setTab} tabs={[
        { id: "analysis", label: t("cases.agents") },
        { id: "timeline", label: t("cases.timeline") },
        { id: "notes", label: t("cases.notes") },
        { id: "tasks", label: t("cases.tasks") },
        { id: "related", label: t("common.details") },
      ]} />

      {tab === "analysis" && (
        <div className="col">
          {d.assessment && (
            <Card title={t("cust.assessment")} meta={`${t("pol.engine")} v${d.assessment.policy_version}`}>
              <div className="grid g2">
                <KV items={[
                  [t("cust.risk_indicator_score"), <ScoreBar key="a" value={d.assessment.risk_indicator_score} />],
                  [t("cust.quality_score"), <ScoreBar key="b" value={d.assessment.data_quality_score} tone="quality" />],
                  [t("cust.sufficiency"), t(`status.${d.assessment.evidence_sufficiency}`)],
                  [t("cust.next_action"), <Chip key="c" icon="chevron">{t(`next.${d.assessment.recommended_next_action}`)}</Chip>],
                ]} />
                <div className="col" style={{ gap: 4 }}>
                  {d.assessment.rationale?.map((r, i) => (
                    <div key={i} className="row small">
                      <Icon name={r.direction === "opposing" ? "checkCircle" : "chevron"} size={13} />
                      <span>{t(`sig.${r.code}`)}</span>
                      <span className="right mono faint">{r.direction === "opposing" ? "—" : `+${r.contribution.toFixed(2)}`}</span>
                    </div>
                  ))}
                </div>
              </div>
              <p className="faint small" style={{ marginTop: 10 }}>{t("cust.score_note")}</p>
            </Card>
          )}
          {d.agent_results.map((r) => <AgentCard key={r.agent} result={r} evidence={evidence} />)}
        </div>
      )}

      {tab === "timeline" && (
        <Card title={t("cases.timeline")}>
          <div className="timeline">
            {d.events.map((e) => (
              <div key={e.id} className="tl-item">
                <div className="row">
                  <strong>{t(`action.${e.event_type}`) !== e.event_type.replace(/_/g, " ").replace(/^\w/, (x) => x.toUpperCase()) ? t(`action.${e.event_type}`) : e.event_type.replace(/_/g, " ")}</strong>
                  {e.from_status && e.to_status && <span className="small faint">{t(`status.${e.from_status}`)} → {t(`status.${e.to_status}`)}</span>}
                  <span className="right small faint">{e.actor_name ?? "system"} · {fmtDate(e.created_at, true)}</span>
                </div>
                {e.reason && <p className="small muted">{e.reason}</p>}
              </div>
            ))}
          </div>
        </Card>
      )}

      {tab === "notes" && (
        <Card title={t("cases.notes")}>
          {c.status !== "closed" && (can("cases.work") || can("cases.approve") || can("committee.decide")) && (
            <form className="col" style={{ marginBottom: 16 }} onSubmit={(e) => { e.preventDefault(); addNote.mutate() }}>
              <textarea className="input" value={note} onChange={(e) => setNote(e.target.value)} maxLength={8000} placeholder={t("cases.add_note")} />
              <button className="btn primary" disabled={!note.trim() || addNote.isPending}><Icon name="plus" />{t("cases.add_note")}</button>
            </form>
          )}
          <div className="list">
            {!d.notes.length && <p className="muted small">{t("common.empty")}</p>}
            {d.notes.map((n) => (
              <div key={n.id} className="list-item">
                <Icon name="file" />
                <span className="col" style={{ gap: 4 }}>
                  <span style={{ whiteSpace: "pre-wrap" }}>{n.body}</span>
                  <span className="faint small">{n.author_name} · {fmtDate(n.created_at, true)}</span>
                </span>
              </div>
            ))}
          </div>
        </Card>
      )}

      {tab === "tasks" && (
        <Card title={t("cases.tasks")}>
          {c.status !== "closed" && can("cases.work") && (
            <form className="row" style={{ marginBottom: 16 }} onSubmit={(e) => { e.preventDefault(); addTask.mutate() }}>
              <input className="input" value={taskTitle} onChange={(e) => setTaskTitle(e.target.value)} maxLength={300} placeholder={t("cases.add_task")} style={{ maxWidth: 420 }} />
              <button className="btn" disabled={taskTitle.trim().length < 3 || addTask.isPending}><Icon name="plus" />{t("cases.add_task")}</button>
            </form>
          )}
          <div className="list">
            {!d.tasks.length && <p className="muted small">{t("common.empty")}</p>}
            {d.tasks.map((task) => (
              <div key={task.id} className="list-item">
                <Icon name={task.status === "done" ? "checkCircle" : "clock"} />
                <span className="col" style={{ gap: 2 }}>
                  <span>{task.title}</span>
                  <span className="faint small">{task.assignee_name}{task.due_at ? ` · ${fmtDate(task.due_at)}` : ""}</span>
                </span>
                <span className="right row">
                  <StatusChip value={task.status === "done" ? "resolved" : "open"} />
                  {task.status === "open" && can("cases.work") && c.status !== "closed" && (
                    <button className="btn sm" onClick={async () => { await api(`/cases/${id}/tasks/${task.id}`, { method: "PATCH", body: { status: "done" } }); invalidate() }}>
                      <Icon name="check" />{t("common.done")}
                    </button>
                  )}
                </span>
              </div>
            ))}
          </div>
        </Card>
      )}

      {tab === "related" && (
        <div className="grid g2">
          <Card title={t("nav.alerts")}>
            <div className="list">
              {!d.alerts.length && <p className="muted small">{t("common.empty")}</p>}
              {d.alerts.map((a) => (
                <div key={a.id} className="list-item"><PriorityChip value={a.priority} /><span>{t(`category.${a.category}`)}</span><span className="right faint small">×{a.occurrences}</span></div>
              ))}
            </div>
          </Card>
          <Card title={t("cases.verifications")}>
            <div className="list">
              {!d.verification_requests.length && <p className="muted small">{t("common.empty")}</p>}
              {d.verification_requests.map((v) => (
                <Link key={v.id} to={`/verifications/${v.id}`} className="list-item" style={{ color: "inherit" }}>
                  <Icon name="id" />
                  <span className="col" style={{ gap: 2 }}>
                    <code>{v.reference}</code>
                    <span className="faint small">{v.requested_fields.map((f) => t(`field.${f}`)).join("، ")}</span>
                  </span>
                  <span className="right"><StatusChip value={v.status} /></span>
                </Link>
              ))}
            </div>
          </Card>
          <Card title={t("cases.reports")}>
            <div className="list">
              {!d.reports.length && <p className="muted small">{t("common.empty")}</p>}
              {d.reports.map((r) => (
                <Link key={r.id} to={`/reports/${r.id}`} className="list-item" style={{ color: "inherit" }}>
                  <Icon name="file" /><code>{r.reference}</code><span>{t(`kind.${r.kind}`)}</span>
                  <span className="right"><StatusChip value={r.status} /></span>
                </Link>
              ))}
            </div>
          </Card>
          <Card title={t("cases.committee")}>
            <div className="list">
              {!d.committee_decisions.length && <p className="muted small">{t("common.empty")}</p>}
              {d.committee_decisions.map((v) => (
                <div key={v.id} className="list-item">
                  <Icon name="gavel" />
                  <span className="col" style={{ gap: 2 }}>
                    <span>{t(`outcome.${v.decision}`)}</span>
                    <span className="faint small">{v.member_name} · {v.reason}</span>
                  </span>
                </div>
              ))}
            </div>
            {d.assignments.filter((a) => a.assignment_role === "committee").length > 0 && (
              <p className="small muted" style={{ marginTop: 8 }}>
                {t("cases.committee_members")}: {d.assignments.filter((a) => a.assignment_role === "committee").map((a) => a.user_name).join("، ")}
              </p>
            )}
          </Card>
          <Card title={t("cases.time")}>
            <KV items={[
              [t("cases.human_time"), hours(c.human_seconds)],
              [t("cases.external_time"), hours(c.external_wait_seconds)],
              [t("cases.machine_time"), hours(c.machine_seconds)],
              [t("common.created"), fmtDate(c.opened_at, true)],
              ...(c.closed_at ? [[t("status.closed"), fmtDate(c.closed_at, true)] as [string, string]] : []),
            ]} />
            {c.decision_reason && <p className="small muted" style={{ marginTop: 8 }}>{c.decision_reason}</p>}
          </Card>
          <Card title={t("common.evidence")}>
            <EvidenceList ids={d.evidence.map((e) => e.id)} evidence={evidence} />
          </Card>
        </div>
      )}

      {action && (
        <TransitionDialog caseId={id} action={action} version={c.lock_version} customerId={d.customer.id} proposedOutcome={c.proposed_outcome}
          onDone={() => { invalidate(); qc.invalidateQueries({ queryKey: ["committee-queue"] }) }} onClose={() => setAction(null)} />
      )}
      {verifyOpen && <VerificationRequestDialog customerId={d.customer.id} caseId={id} onClose={() => { setVerifyOpen(false); invalidate() }} />}
      {decide === "committee" && (
        <CommitteeDecisionDialog caseId={id} outcomes={d.outcomes} onClose={() => setDecide(null)} onDone={() => { invalidate(); qc.invalidateQueries({ queryKey: ["committee-queue"] }) }} />
      )}
    </>
  )
}

function CommitteeDecisionDialog({ caseId, outcomes, onClose, onDone }: { caseId: string; outcomes: string[]; onClose: () => void; onDone: () => void }) {
  const { t } = useI18n()
  const [decision, setDecision] = useState("")
  return (
    <ReasonDialog title={t("action.committee_decide")} onClose={onClose} minLength={decision ? 5 : 99999}
      onConfirm={async (reason) => { await api(`/cases/${caseId}/committee-decisions`, { body: { decision, reason } }); toast(t("common.done")); onDone() }}>
      <label className="field">{t("cases.outcome")}
        <select className="input" value={decision} onChange={(e) => setDecision(e.target.value)} required>
          <option value="">—</option>
          {outcomes.map((o) => <option key={o} value={o}>{t(`outcome.${o}`)}</option>)}
        </select>
      </label>
    </ReasonDialog>
  )
}
