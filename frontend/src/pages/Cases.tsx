import { useQuery, useQueryClient } from "@tanstack/react-query"
import { useState } from "react"
import { useNavigate, useSearchParams } from "react-router-dom"
import { api, newIdempotencyKey } from "../api/client"
import { DataTable } from "../components/DataTable"
import { Icon } from "../components/Icon"
import { Chip, Dialog, PageHead, PriorityChip, ReasonDialog, StatusChip, errorMessage, toast } from "../components/ui"
import { useI18n } from "../i18n"
import { useAuth } from "../lib/auth"

export type CaseRow = {
  id: string
  reference: string
  status: string
  priority: string
  categories: string[]
  opened_at: string
  sla_due_at: string
  outcome: string | null
  proposed_outcome: string | null
  owner_id: string | null
  customer_id: string
  customer_name: string
  customer_name_ar: string | null
  owner_name: string | null
  overdue: boolean
  lock_version: number
}

export function CasesPage() {
  const { t, locale, fmtDate } = useI18n()
  const nav = useNavigate()
  const [sp] = useSearchParams()
  const [status, setStatus] = useState("")
  const [priority, setPriority] = useState("")
  const [mine, setMine] = useState(false)
  const [overdue, setOverdue] = useState(sp.get("overdue") === "1")
  const [includeClosed, setIncludeClosed] = useState(false)
  const [q, setQ] = useState("")
  const [search, setSearch] = useState("")
  const name = (r: CaseRow) => (locale === "ar" && r.customer_name_ar ? r.customer_name_ar : r.customer_name)
  return (
    <>
      <PageHead title={t("cases.title")} sub={t("cases.sub")} />
      <form className="filters" onSubmit={(e) => { e.preventDefault(); setSearch(q.trim()) }}>
        <label className="field">{t("common.search")}<input className="input" value={q} onChange={(e) => setQ(e.target.value)} placeholder={t("cases.reference")} maxLength={60} /></label>
        <label className="field">{t("common.status")}
          <select className="input" value={status} onChange={(e) => setStatus(e.target.value)}>
            <option value="">{t("common.all")}</option>
            {["new", "triaged", "assigned", "under_review", "awaiting_verification", "reanalysis", "manager_review", "committee_review", "reopened", "closed"].map((s) => (
              <option key={s} value={s}>{t(`status.${s}`)}</option>
            ))}
          </select>
        </label>
        <label className="field">{t("common.priority")}
          <select className="input" value={priority} onChange={(e) => setPriority(e.target.value)}>
            <option value="">{t("common.all")}</option>
            {["urgent", "priority_review", "routine_review", "verification_needed"].map((s) => <option key={s} value={s}>{t(`priority.${s}`)}</option>)}
          </select>
        </label>
        <label className="check"><input type="checkbox" checked={mine} onChange={(e) => setMine(e.target.checked)} />{t("cases.mine")}</label>
        <label className="check"><input type="checkbox" checked={overdue} onChange={(e) => setOverdue(e.target.checked)} />{t("cases.overdue_only")}</label>
        <label className="check"><input type="checkbox" checked={includeClosed} onChange={(e) => setIncludeClosed(e.target.checked)} />{t("cases.include_closed")}</label>
        <button className="btn"><Icon name="search" />{t("common.search")}</button>
      </form>
      <DataTable<CaseRow>
        path="/cases"
        params={{ status, priority, mine, overdue, open_only: !includeClosed, q: search }}
        defaultSort="sla"
        onRowClick={(r) => nav(`/cases/${r.id}`)}
        columns={[
          { key: "ref", label: t("cases.reference"), sort: "reference", render: (r) => <code>{r.reference}</code> },
          { key: "customer", label: t("common.customer"), render: (r) => name(r) },
          { key: "priority", label: t("common.priority"), sort: "priority", render: (r) => <PriorityChip value={r.priority} /> },
          { key: "status", label: t("common.status"), render: (r) => <StatusChip value={r.status} /> },
          { key: "cats", label: t("cases.categories"), render: (r) => <span className="row">{r.categories.map((c) => <Chip key={c} icon="flag">{t(`category.${c}`)}</Chip>)}</span> },
          { key: "owner", label: t("common.owner"), render: (r) => r.owner_name ?? <span className="faint">{t("common.unassigned")}</span> },
          { key: "sla", label: t("cases.sla"), sort: "sla", render: (r) => (
            <span className="row">{r.overdue && <Icon name="alert" label={t("common.overdue")} className="chip-icon" size={14} />}
              <span className={`small ${r.overdue ? "" : "muted"}`} style={r.overdue ? { color: "var(--critical)" } : undefined}>{fmtDate(r.sla_due_at, true)}</span></span>
          ) },
        ]}
      />
    </>
  )
}

// ----------------------------------------------------------------- transition dialog

type ActionProps = { caseId: string; action: string; version: number; customerId: string; proposedOutcome?: string | null; onDone: () => void; onClose: () => void }

function TransitionDialog({ caseId, action, version, proposedOutcome, onDone, onClose }: ActionProps) {
  const { t } = useI18n()
  const [assignee, setAssignee] = useState("")
  const [priority, setPriority] = useState("")
  // An approver confirms the analyst's proposed outcome (and may still change it), rather than re-entering it.
  const [outcome, setOutcome] = useState(action === "propose_closure" ? "" : proposedOutcome ?? "")
  const [members, setMembers] = useState<string[]>([])
  const needsAssignee = action === "assign"
  const needsOutcome = ["propose_closure", "approve_closure", "finalize_committee"].includes(action)
  const needsCommittee = action === "escalate_to_committee"
  const people = useQuery({
    queryKey: ["assignable", needsCommittee ? "committee_member" : "analyst"],
    queryFn: () => api<{ id: string; display_name: string; display_name_ar: string | null; open_cases: number }[]>(`/assignable-users?role=${needsCommittee ? "committee_member" : "analyst"}`),
    enabled: needsAssignee || needsCommittee,
  })
  const noReason = ["start_review"].includes(action)
  const body = (reason: string) => ({
    action, reason: reason || undefined, expected_version: version,
    ...(needsAssignee ? { assignee_id: assignee } : {}),
    ...(action === "triage" && priority ? { priority } : {}),
    ...(needsOutcome ? { outcome } : {}),
    ...(needsCommittee ? { committee_member_ids: members } : {}),
  })
  const submit = async (reason: string) => {
    await api(`/cases/${caseId}/transitions`, { body: body(reason), headers: { "Idempotency-Key": newIdempotencyKey(action) } })
    toast(t(`action.${action}`))
    onDone()
  }
  const fields = (
    <>
      {needsAssignee && (
        <label className="field">{t("cases.assignee")}
          <select className="input" value={assignee} onChange={(e) => setAssignee(e.target.value)} required>
            <option value="">—</option>
            {people.data?.map((p) => <option key={p.id} value={p.id}>{p.display_name} ({p.open_cases})</option>)}
          </select>
        </label>
      )}
      {action === "triage" && (
        <label className="field">{t("common.priority")}
          <select className="input" value={priority} onChange={(e) => setPriority(e.target.value)}>
            <option value="">—</option>
            {["urgent", "priority_review", "routine_review", "verification_needed"].map((s) => <option key={s} value={s}>{t(`priority.${s}`)}</option>)}
          </select>
        </label>
      )}
      {needsOutcome && (
        <label className="field">{t("cases.outcome")}
          <select className="input" value={outcome} onChange={(e) => setOutcome(e.target.value)} required>
            <option value="">—</option>
            {["no_further_action", "insufficient_information", "escalated", "referred_for_reporting"].map((s) => <option key={s} value={s}>{t(`outcome.${s}`)}</option>)}
          </select>
        </label>
      )}
      {needsCommittee && (
        <fieldset className="field" style={{ border: "none", padding: 0 }}>
          <legend>{t("cases.committee_members")}</legend>
          {people.data?.map((p) => (
            <label key={p.id} className="check">
              <input type="checkbox" checked={members.includes(p.id)} onChange={(e) => setMembers((m) => (e.target.checked ? [...m, p.id] : m.filter((x) => x !== p.id)))} />
              {p.display_name}
            </label>
          ))}
        </fieldset>
      )}
    </>
  )
  if (noReason) {
    return (
      <Dialog title={t(`action.${action}`)} onClose={onClose} footer={
        <><button className="btn ghost" onClick={onClose}>{t("common.cancel")}</button>
          <button className="btn primary" onClick={async () => { try { await submit("") ; onClose() } catch (e) { toast(errorMessage(t, e), true) } }}>{t("common.confirm")}</button></>
      }>{fields}</Dialog>
    )
  }
  const blocked = (needsAssignee && !assignee) || (needsOutcome && !outcome) || (needsCommittee && members.length < 2)
  return (
    <ReasonDialog title={t(`action.${action}`)} onClose={onClose} onConfirm={submit} minLength={blocked ? 99999 : 5}
      danger={["approve_closure", "reopen", "return_to_analyst"].includes(action)}>
      {fields}
      {blocked && <p className="form-error"><Icon name="info" />{t("err.validation_error")}</p>}
    </ReasonDialog>
  )
}

export { TransitionDialog }

export function useCaseActions(caseId: string) {
  const qc = useQueryClient()
  return () => {
    qc.invalidateQueries({ queryKey: ["case", caseId] })
    qc.invalidateQueries({ queryKey: ["/cases"] })
    qc.invalidateQueries({ queryKey: ["dashboard"] })
  }
}

export function CommitteeQueuePage() {
  const { t, locale, fmtDate } = useI18n()
  const nav = useNavigate()
  const q = useQuery({ queryKey: ["committee-queue"], queryFn: () => api<(CaseRow & { my_decision: string | null; votes: number })[]>("/committee/queue") })
  const { can } = useAuth()
  if (!can("committee.decide")) return null
  return (
    <>
      <PageHead title={t("committee.title")} sub={t("committee.sub")} />
      {q.isLoading ? <p className="muted">{t("common.loading")}</p> : !q.data?.length ? <p className="muted">{t("common.empty")}</p> : (
        <div className="grid g2">
          {q.data.map((c) => (
            <section key={c.id} className="card raised">
              <div className="card-head">
                <h3><code>{c.reference}</code></h3>
                <PriorityChip value={c.priority} />
              </div>
              <p>{locale === "ar" && c.customer_name_ar ? c.customer_name_ar : c.customer_name}</p>
              <p className="small muted">{t("cases.sla")}: {fmtDate(c.sla_due_at, true)} · {t("committee.votes")}: {c.votes}</p>
              <div className="row" style={{ marginTop: 12 }}>
                {c.my_decision ? <Chip tone="ok" icon="check">{t("committee.my_decision")}: {t(`outcome.${c.my_decision}`)}</Chip>
                  : <Chip tone="warning" icon="clock">{t("status.pending")}</Chip>}
                <button className="btn right" onClick={() => nav(`/cases/${c.id}`)}><Icon name="chevron" />{t("common.open")}</button>
              </div>
            </section>
          ))}
        </div>
      )}
    </>
  )
}
