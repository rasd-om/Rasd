import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query"
import { useState } from "react"
import { api } from "../api/client"
import { DataTable } from "../components/DataTable"
import { Icon } from "../components/Icon"
import { Card, Chip, Dialog, ErrorState, KV, Loading, PageHead, ReasonDialog, StatusChip, errorMessage, toast } from "../components/ui"
import { useI18n } from "../i18n"
import { useAuth } from "../lib/auth"

// ----------------------------------------------------------------- audit

type AuditRow = {
  id: number; occurred_at: string; actor_name: string | null; actor_roles: string[]; action: string; resource_type: string
  resource_id: string | null; outcome: string; reason: string | null; correlation_id: string | null; ip: string | null
  change_summary: Record<string, unknown>; hash: string | null
}

export function AuditPage() {
  const { t, fmtDate, fmtNum } = useI18n()
  const [action, setAction] = useState("")
  const [outcome, setOutcome] = useState("")
  const [resourceType, setResourceType] = useState("")
  const [actor, setActor] = useState("")
  const [open, setOpen] = useState<AuditRow | null>(null)
  const verify = useMutation({
    mutationFn: () => api<{ checked: number; intact: boolean; first_broken_id: number | null }>("/audit/verify-chain", { method: "POST" }),
  })
  return (
    <>
      <PageHead title={t("audit.title")} sub={t("audit.sub")} actions={
        <button className="btn" disabled={verify.isPending} onClick={() => verify.mutate()}><Icon name="shield" />{t("audit.verify")}</button>
      } />
      {verify.data && (
        <Card className="raised">
          <p className="row">
            {verify.data.intact
              ? <><Chip tone="ok" icon="checkCircle">{t("audit.intact")}</Chip><span className="muted">{fmtNum(verify.data.checked)} {t("audit.checked")}</span></>
              : <Chip tone="critical" icon="alert">{t("audit.broken")} #{verify.data.first_broken_id}</Chip>}
          </p>
        </Card>
      )}
      {verify.error && <ErrorState error={verify.error} />}
      <div className="filters">
        <label className="field">{t("audit.action")}<input className="input" value={action} onChange={(e) => setAction(e.target.value)} placeholder="case." maxLength={80} /></label>
        <label className="field">{t("audit.actor")}<input className="input" value={actor} onChange={(e) => setActor(e.target.value)} maxLength={80} /></label>
        <label className="field">{t("audit.resource")}
          <select className="input" value={resourceType} onChange={(e) => setResourceType(e.target.value)}>
            <option value="">{t("common.all")}</option>
            {["case", "customer", "user", "report", "policy", "verification_request", "document", "alert", "job", "audit_log", "simulation_run", "ingestion_batch", "identity_candidate", "data_quality_issue", "behavior_snapshot", "context_event", "trade_record", "session", "tenant"].map((s) => <option key={s} value={s}>{s.replace(/_/g, " ")}</option>)}
          </select>
        </label>
        <label className="field">{t("audit.outcome")}
          <select className="input" value={outcome} onChange={(e) => setOutcome(e.target.value)}>
            <option value="">{t("common.all")}</option>
            <option value="success">{t("outcome.success")}</option>
            <option value="denied">{t("outcome.denied")}</option>
          </select>
        </label>
      </div>
      <DataTable<AuditRow>
        path="/audit"
        params={{ action, outcome, resource_type: resourceType, actor }}
        defaultSort="-id"
        rowKey={(r) => String(r.id)}
        onRowClick={(r) => setOpen(r)}
        columns={[
          { key: "when", label: t("audit.when"), sort: "occurred", render: (r) => <span className="small">{fmtDate(r.occurred_at, true)}</span> },
          { key: "actor", label: t("audit.actor"), render: (r) => (
            <span className="col" style={{ gap: 0 }}><span>{r.actor_name ?? "system"}</span>
              <span className="faint small">{r.actor_roles?.map((x) => t(`role.${x}`)).join("، ")}</span></span>
          ) },
          { key: "action", label: t("audit.action"), render: (r) => <code className="small">{r.action}</code> },
          { key: "resource", label: t("audit.resource"), render: (r) => <span className="small">{r.resource_type}<span className="faint"> {r.resource_id?.slice(0, 8)}</span></span> },
          { key: "outcome", label: t("audit.outcome"), render: (r) => <StatusChip value={r.outcome === "success" ? "ok" : "denied"} prefix="outcome" /> },
          { key: "reason", label: t("common.reason"), render: (r) => <span className="small muted">{(r.reason ?? "").slice(0, 60)}</span> },
        ]}
      />
      {open && (
        <Dialog title={open.action} onClose={() => setOpen(null)} wide>
          <KV items={[
            [t("audit.when"), fmtDate(open.occurred_at, true)],
            [t("audit.actor"), `${open.actor_name ?? "system"} (${open.actor_roles?.join(", ")})`],
            [t("audit.resource"), `${open.resource_type} ${open.resource_id ?? ""}`],
            [t("audit.outcome"), open.outcome],
            [t("common.reason"), open.reason ?? "—"],
            [t("common.request_id"), <code key="c" className="small">{open.correlation_id ?? "—"}</code>],
            ["IP", open.ip ?? "—"],
            ["hash", <code key="h" className="small" style={{ wordBreak: "break-all" }}>{open.hash}</code>],
          ]} />
          <details open>
            <summary className="muted small">{t("common.details")}</summary>
            <pre className="mono small" style={{ overflowX: "auto", direction: "ltr" }}>{JSON.stringify(open.change_summary, null, 2)}</pre>
          </details>
        </Dialog>
      )}
    </>
  )
}

// ----------------------------------------------------------------- users & roles

type User = {
  id: string; username: string; display_name: string; display_name_ar: string | null; email: string | null; roles: string[]
  active: boolean; locked: boolean; mfa_enabled: boolean; branch_code: string | null; last_login_at: string | null
  must_change_password: boolean; temporary_password?: string
}

export function UsersPage() {
  const { t, fmtDate } = useI18n()
  const qc = useQueryClient()
  const [create, setCreate] = useState(false)
  const [editRoles, setEditRoles] = useState<User | null>(null)
  const [temp, setTemp] = useState<string | null>(null)
  const q = useQuery({ queryKey: ["users"], queryFn: () => api<User[]>("/users") })
  const roles = useQuery({ queryKey: ["roles"], queryFn: () => api<{ role: string; permissions: string[]; allowed: boolean }[]>("/roles") })
  const patch = useMutation({
    mutationFn: ({ id, body }: { id: string; body: Record<string, unknown> }) => api<User>(`/users/${id}`, { method: "PATCH", body }),
    onSuccess: (u) => { if (u.temporary_password) setTemp(u.temporary_password); qc.invalidateQueries({ queryKey: ["users"] }) },
    onError: (e) => toast(errorMessage(t, e), true),
  })
  if (q.isLoading) return <Loading rows={6} />
  if (q.error) return <ErrorState error={q.error} onRetry={() => q.refetch()} />
  return (
    <>
      <PageHead title={t("users.title")} sub={t("users.sub")} actions={
        <button className="btn primary" onClick={() => setCreate(true)}><Icon name="plus" />{t("users.new")}</button>
      } />
      <div className="table-wrap">
        <table className="table">
          <thead><tr>
            <th>{t("users.username")}</th><th>{t("users.display_name")}</th><th>{t("users.roles")}</th><th>{t("common.branch")}</th>
            <th>{t("common.status")}</th><th>{t("users.mfa")}</th><th>{t("users.last_login")}</th><th>{t("common.actions")}</th>
          </tr></thead>
          <tbody>
            {q.data!.map((u) => (
              <tr key={u.id}>
                <td><code>{u.username}</code></td>
                <td><span className="col" style={{ gap: 0 }}><span>{u.display_name}</span><span className="faint small">{u.display_name_ar}</span></span></td>
                <td><span className="row">{u.roles.map((r) => <Chip key={r} icon="shield">{t(`role.${r}`)}</Chip>)}</span></td>
                <td>{u.branch_code ?? "—"}</td>
                <td><span className="row">
                  <StatusChip value={u.active ? "active" : "dismissed"} />
                  {u.locked && <Chip tone="critical" icon="lock">{t("users.locked")}</Chip>}
                  {u.must_change_password && <Chip tone="warning" icon="clock">{t("login.change_password")}</Chip>}
                </span></td>
                <td>{u.mfa_enabled ? <Chip tone="ok" icon="check">{t("common.yes")}</Chip> : <Chip tone="muted" icon="minus">{t("common.no")}</Chip>}</td>
                <td className="small muted">{fmtDate(u.last_login_at, true)}</td>
                <td>
                  <span className="row">
                    <button className="btn sm ghost" onClick={() => setEditRoles(u)}><Icon name="shield" />{t("users.edit_roles")}</button>
                    {u.locked && <button className="btn sm ghost" onClick={() => patch.mutate({ id: u.id, body: { unlock: true, reason: "Unlocked by administrator" } })}><Icon name="lock" />{t("users.unlock")}</button>}
                    <button className="btn sm ghost" onClick={() => patch.mutate({ id: u.id, body: { reset_password: true, reason: "Password reset by administrator" } })}><Icon name="refresh" />{t("users.reset_password")}</button>
                    <button className="btn sm ghost" onClick={() => patch.mutate({ id: u.id, body: { active: !u.active, reason: u.active ? "Deactivated by administrator" : "Reactivated by administrator" } })}>
                      <Icon name={u.active ? "x" : "check"} />{u.active ? t("users.deactivate") : t("users.activate")}
                    </button>
                  </span>
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      {create && <CreateUserDialog roles={roles.data ?? []} onClose={() => setCreate(false)} onCreated={(pw) => { setTemp(pw); qc.invalidateQueries({ queryKey: ["users"] }) }} />}
      {editRoles && (
        <EditRolesDialog user={editRoles} roles={roles.data ?? []} onClose={() => setEditRoles(null)}
          onSaved={() => qc.invalidateQueries({ queryKey: ["users"] })} />
      )}
      {temp && (
        <Dialog title={t("users.temp_password")} onClose={() => setTemp(null)}>
          <code className="input" style={{ userSelect: "all", direction: "ltr", fontSize: 16 }}>{temp}</code>
        </Dialog>
      )}
    </>
  )
}

function CreateUserDialog({ roles, onClose, onCreated }: { roles: { role: string; allowed: boolean }[]; onClose: () => void; onCreated: (pw: string) => void }) {
  const { t } = useI18n()
  const [f, setF] = useState({ username: "", display_name: "", display_name_ar: "", email: "", branch_code: "", locale: "ar" })
  const [sel, setSel] = useState<string[]>([])
  return (
    <ReasonDialog title={t("users.new")} onClose={onClose} minLength={f.username && f.display_name && sel.length ? 5 : 99999}
      onConfirm={async (reason) => {
        const u = await api<User>("/users", {
          body: {
            username: f.username.trim().toLowerCase(), display_name: f.display_name.trim(),
            display_name_ar: f.display_name_ar.trim() || null, email: f.email.trim() || null,
            roles: sel, branch_code: f.branch_code.trim() || null, locale: f.locale, reason,
          },
        })
        onCreated(u.temporary_password!)
      }}>
      <div className="grid g2">
        <label className="field">{t("users.username")}<input className="input" value={f.username} onChange={(e) => setF({ ...f, username: e.target.value })} pattern="[a-z0-9][a-z0-9._\-]{2,79}" required /></label>
        <label className="field">{t("common.branch")}<input className="input" value={f.branch_code} onChange={(e) => setF({ ...f, branch_code: e.target.value })} maxLength={20} /></label>
        <label className="field">{t("users.display_name")}<input className="input" value={f.display_name} onChange={(e) => setF({ ...f, display_name: e.target.value })} required /></label>
        <label className="field">{t("users.display_name_ar")}<input className="input" value={f.display_name_ar} onChange={(e) => setF({ ...f, display_name_ar: e.target.value })} /></label>
      </div>
      <fieldset className="field" style={{ border: "none", padding: 0 }}>
        <legend>{t("users.roles")}</legend>
        <div className="row">
          {roles.filter((r) => r.allowed).map((r) => (
            <label key={r.role} className="check">
              <input type="checkbox" checked={sel.includes(r.role)} onChange={(e) => setSel((x) => (e.target.checked ? [...x, r.role] : x.filter((y) => y !== r.role)))} />
              {t(`role.${r.role}`)}
            </label>
          ))}
        </div>
      </fieldset>
    </ReasonDialog>
  )
}

function EditRolesDialog({ user, roles, onClose, onSaved }: { user: User; roles: { role: string; allowed: boolean; permissions: string[] }[]; onClose: () => void; onSaved: () => void }) {
  const { t } = useI18n()
  const [sel, setSel] = useState<string[]>(user.roles)
  return (
    <ReasonDialog title={`${t("users.edit_roles")}: ${user.username}`} onClose={onClose} minLength={sel.length ? 5 : 99999}
      onConfirm={async (reason) => { await api(`/users/${user.id}`, { method: "PATCH", body: { roles: sel, reason } }); toast(t("common.done")); onSaved() }}>
      <div className="col">
        {roles.filter((r) => r.allowed).map((r) => (
          <label key={r.role} className="check">
            <input type="checkbox" checked={sel.includes(r.role)} onChange={(e) => setSel((x) => (e.target.checked ? [...x, r.role] : x.filter((y) => y !== r.role)))} />
            <span className="col" style={{ gap: 0 }}>
              <span>{t(`role.${r.role}`)}</span>
              <span className="faint small">{r.permissions.length} permissions</span>
            </span>
          </label>
        ))}
      </div>
    </ReasonDialog>
  )
}

// ----------------------------------------------------------------- policies

type Policy = {
  id: string; version: number; status: string; config: Record<string, unknown>; change_reason: string | null
  replay_result: { sample?: number; changed?: number; unavailable?: boolean; note?: string; transitions?: Record<string, number>; examples?: { external_id: string; from: string; to: string }[] }
  created_at: string; activated_at: string | null; based_on_version: number | null
}

export function PoliciesPage() {
  const { t, fmtDate, fmtNum } = useI18n()
  const { can } = useAuth()
  const qc = useQueryClient()
  const [propose, setPropose] = useState(false)
  const [detail, setDetail] = useState<string | null>(null)
  const q = useQuery({ queryKey: ["policies"], queryFn: () => api<{ items: Policy[]; engine_version: string; agent_versions: Record<string, string>; defaults: Record<string, unknown> }>("/policies") })
  if (q.isLoading) return <Loading rows={6} />
  if (q.error) return <ErrorState error={q.error} onRetry={() => q.refetch()} />
  const active = q.data!.items.find((p) => p.status === "active")
  return (
    <>
      <PageHead title={t("pol.title")} sub={t("pol.sub")} actions={
        can("policies.propose") ? <button className="btn primary" onClick={() => setPropose(true)}><Icon name="plus" />{t("pol.propose")}</button> : undefined
      } />
      <div className="row">
        <Chip icon="sliders">{t("pol.active")}: v{active?.version ?? "—"}</Chip>
        <Chip icon="activity">{t("pol.engine")} {q.data!.engine_version}</Chip>
        {Object.entries(q.data!.agent_versions).map(([k, v]) => <Chip key={k} icon="check">{t(`agent.${k}`)} {v}</Chip>)}
      </div>
      <div className="table-wrap">
        <table className="table">
          <thead><tr><th>{t("common.version")}</th><th>{t("common.status")}</th><th>{t("pol.change_reason")}</th><th>{t("pol.replay")}</th><th>{t("common.created")}</th><th>{t("common.actions")}</th></tr></thead>
          <tbody>
            {q.data!.items.map((p) => (
              <tr key={p.id}>
                <td className="mono">v{p.version}{p.based_on_version ? <span className="faint small"> ← v{p.based_on_version}</span> : null}</td>
                <td><StatusChip value={p.status} /></td>
                <td className="small">{p.change_reason ?? "—"}</td>
                <td className="small">
                  {p.replay_result?.sample
                    ? <span>{fmtNum(p.replay_result.changed ?? 0)} / {fmtNum(p.replay_result.sample)} {t("pol.changed")}</span>
                    : p.replay_result?.unavailable ? <span className="muted" title={p.replay_result.note}>{t("pol.replay_unavailable")}</span>
                    : p.status === "draft" ? <span className="muted">{t("pol.replay_pending")}</span> : "—"}
                </td>
                <td className="small muted">{fmtDate(p.created_at)}</td>
                <td>
                  <span className="row">
                    <button className="btn sm ghost" onClick={() => setDetail(p.id)}><Icon name="eye" />{t("common.view")}</button>
                    <PolicyActions policy={p} onDone={() => qc.invalidateQueries({ queryKey: ["policies"] })} />
                  </span>
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      {propose && <ProposePolicyDialog defaults={q.data!.defaults} activeConfig={active?.config ?? {}} onClose={() => setPropose(false)} onDone={() => qc.invalidateQueries({ queryKey: ["policies"] })} />}
      {detail && <PolicyDetailDialog id={detail} onClose={() => setDetail(null)} />}
    </>
  )
}

function PolicyActions({ policy, onDone }: { policy: Policy; onDone: () => void }) {
  const { t } = useI18n()
  const { can } = useAuth()
  const [action, setAction] = useState<string | null>(null)
  const actions: string[] = []
  if (policy.status === "draft" && can("policies.propose")) actions.push("submit")
  if (policy.status === "pending_approval" && can("policies.approve")) actions.push("approve", "reject")
  if (policy.status === "approved" && can("policies.approve")) actions.push("activate")
  if (policy.status === "retired" && can("policies.approve")) actions.push("rollback")
  return (
    <>
      {actions.map((a) => (
        <button key={a} className={`btn sm ${a === "approve" || a === "activate" ? "primary" : a === "reject" ? "danger" : ""}`} onClick={() => setAction(a)}>
          {t(`act.${a}`)}
        </button>
      ))}
      {action && (
        <ReasonDialog title={t(`act.${action}`)} danger={action === "reject" || action === "activate"} onClose={() => setAction(null)}
          onConfirm={async (reason) => { await api(`/policies/${policy.id}/actions`, { body: { action, reason } }); toast(t("common.done")); onDone() }}>
          {action === "activate" && <p className="muted small"><Icon name="info" size={13} /> {t("common.queued")}</p>}
        </ReasonDialog>
      )}
    </>
  )
}

function ProposePolicyDialog({ defaults, activeConfig, onClose, onDone }: { defaults: Record<string, unknown>; activeConfig: Record<string, unknown>; onClose: () => void; onDone: () => void }) {
  const { t } = useI18n()
  const [text, setText] = useState(JSON.stringify(activeConfig ?? defaults, null, 2))
  const [valid, setValid] = useState(true)
  return (
    <ReasonDialog title={t("pol.propose")} onClose={onClose} minLength={valid ? 10 : 99999}
      onConfirm={async (reason) => {
        await api("/policies", { body: { config: JSON.parse(text), change_reason: reason } })
        toast(t("common.queued"))
        onDone()
      }}>
      <label className="field">{t("pol.config")}
        <textarea className="input mono" style={{ minHeight: 280, direction: "ltr" }} value={text} aria-invalid={!valid}
          onChange={(e) => { setText(e.target.value); try { JSON.parse(e.target.value); setValid(true) } catch { setValid(false) } }} />
      </label>
      {!valid && <p className="form-error"><Icon name="alert" />JSON</p>}
    </ReasonDialog>
  )
}

function PolicyDetailDialog({ id, onClose }: { id: string; onClose: () => void }) {
  const { t, fmtNum } = useI18n()
  const q = useQuery({ queryKey: ["policy", id], queryFn: () => api<{ policy: Policy; diff_vs_active: Record<string, { from: unknown; to: unknown }>; active_version: number }>(`/policies/${id}`) })
  return (
    <Dialog title={`${t("pol.title")} v${q.data?.policy.version ?? ""}`} onClose={onClose} wide>
      {q.isLoading ? <Loading /> : q.error ? <ErrorState error={q.error} /> : (
        <>
          <h3>{t("pol.diff")} (v{q.data!.active_version})</h3>
          {!Object.keys(q.data!.diff_vs_active).length ? <p className="muted small">{t("common.none")}</p> : (
            <div className="table-wrap"><table className="table">
              <thead><tr><th>{t("dq.field")}</th><th>{t("common.previous")}</th><th>{t("common.next")}</th></tr></thead>
              <tbody>
                {Object.entries(q.data!.diff_vs_active).map(([k, v]) => (
                  <tr key={k}><td className="mono small">{k}</td><td className="mono">{JSON.stringify(v.from)}</td><td className="mono" style={{ color: "var(--accent)" }}>{JSON.stringify(v.to)}</td></tr>
                ))}
              </tbody>
            </table></div>
          )}
          {q.data!.policy.replay_result?.sample ? (
            <>
              <h3>{t("pol.replay")}</h3>
              <p className="small">{fmtNum(q.data!.policy.replay_result.changed ?? 0)} / {fmtNum(q.data!.policy.replay_result.sample ?? 0)} {t("pol.changed")}</p>
              <div className="row">
                {Object.entries(q.data!.policy.replay_result.transitions ?? {}).filter(([k]) => k.split("->")[0] !== k.split("->")[1]).map(([k, v]) => (
                  <Chip key={k} icon="chevron">{k.split("->").map((x) => t(`route.${x}`)).join(" → ")}: {fmtNum(v)}</Chip>
                ))}
              </div>
            </>
          ) : null}
          <details>
            <summary className="muted small">{t("pol.config")}</summary>
            <pre className="mono small" style={{ overflowX: "auto", direction: "ltr" }}>{JSON.stringify(q.data!.policy.config, null, 2)}</pre>
          </details>
        </>
      )}
    </Dialog>
  )
}

// ----------------------------------------------------------------- simulation lab

type SimRun = { id: string; dataset_version: string; seed: number; engine_version: string; policy_version: number | null; split: string; status: string; hardware: Record<string, unknown>; created_at: string; finished_at: string | null; error: string | null; progress: Record<string, unknown> }
type Bench = { id: string; system: string; scope: string; n: number; tp: number; fp: number; tn: number; fn: number; metrics: Record<string, unknown> }

export function SimulationPage() {
  const { t, fmtDate } = useI18n()
  const { can } = useAuth()
  const qc = useQueryClient()
  const [start, setStart] = useState(false)
  const [open, setOpen] = useState<string | null>(null)
  const q = useQuery({ queryKey: ["simulation-runs"], queryFn: () => api<SimRun[]>("/simulation/runs"), refetchInterval: 10_000 })
  if (q.isLoading) return <Loading rows={5} />
  if (q.error) return <ErrorState error={q.error} onRetry={() => q.refetch()} />
  return (
    <>
      <PageHead title={t("sim.title")} sub={t("sim.sub")} actions={
        can("simulation.run") ? <button className="btn primary" onClick={() => setStart(true)}><Icon name="flask" />{t("sim.run")}</button> : undefined
      } />
      <Card className="raised"><p className="small" style={{ color: "var(--warning)" }}><Icon name="alert" size={14} /> {t("sim.disclaimer")}</p></Card>
      {!q.data!.length ? <Card><p className="muted">{t("common.empty")}</p></Card> : (
        <div className="table-wrap"><table className="table">
          <thead><tr><th>{t("common.created")}</th><th>{t("sim.split")}</th><th>{t("common.status")}</th><th>{t("dash.dataset")}</th><th>{t("pol.engine")}</th><th>{t("common.actions")}</th></tr></thead>
          <tbody>
            {q.data!.map((r) => (
              <tr key={r.id}>
                <td className="small muted">{fmtDate(r.created_at, true)}</td>
                <td>{r.split}</td>
                <td><StatusChip value={r.status} />{r.error && <span className="small" style={{ color: "var(--critical)" }}> {r.error.slice(0, 60)}</span>}</td>
                <td className="small">{r.dataset_version} · seed {r.seed}</td>
                <td className="small">{r.engine_version} / policy v{r.policy_version}</td>
                <td><button className="btn sm ghost" onClick={() => setOpen(r.id)}><Icon name="eye" />{t("common.view")}</button></td>
              </tr>
            ))}
          </tbody>
        </table></div>
      )}
      {start && (
        <SimStartDialog onClose={() => setStart(false)} onDone={() => qc.invalidateQueries({ queryKey: ["simulation-runs"] })} />
      )}
      {open && <SimDetail id={open} onClose={() => setOpen(null)} />}
    </>
  )
}

function SimStartDialog({ onClose, onDone }: { onClose: () => void; onDone: () => void }) {
  const { t } = useI18n()
  const [split, setSplit] = useState("test")
  return (
    <ReasonDialog title={t("sim.run")} onClose={onClose}
      onConfirm={async (reason) => { await api("/simulation/runs", { body: { split, reason } }); toast(t("common.queued")); onDone() }}>
      <label className="field">{t("sim.split")}
        <select className="input" value={split} onChange={(e) => setSplit(e.target.value)}>
          {["test", "validation", "train", "all"].map((s) => <option key={s} value={s}>{s}</option>)}
        </select>
      </label>
      <p className="muted small">{t("sim.disclaimer")}</p>
    </ReasonDialog>
  )
}

function SimDetail({ id, onClose }: { id: string; onClose: () => void }) {
  const { t, fmtNum, fmtPct } = useI18n()
  const q = useQuery({
    queryKey: ["simulation", id],
    queryFn: () => api<{ run: SimRun; results: Bench[]; disclaimer: string }>(`/simulation/runs/${id}`),
    refetchInterval: (x) => (x.state.data && ["queued", "running"].includes(x.state.data.run.status) ? 3000 : false),
  })
  const metric = (b: Bench | undefined, k: string) => (b?.metrics?.[k] as number | undefined)
  return (
    <Dialog title={t("sim.title")} onClose={onClose} wide>
      {q.isLoading ? <Loading /> : q.error ? <ErrorState error={q.error} /> : (
        <>
          <div className="row"><StatusChip value={q.data!.run.status} /><Chip icon="flask">{q.data!.run.split}</Chip><Chip icon="activity">seed {q.data!.run.seed}</Chip></div>
          {q.data!.run.status === "running" && <p className="muted small">{JSON.stringify(q.data!.run.progress)}</p>}
          {(() => {
            const overall = q.data!.results.filter((r) => r.scope === "overall")
            const rasd = overall.find((r) => r.system === "rasd")
            const base = overall.find((r) => r.system === "baseline")
            if (!rasd) return <p className="muted">{t("common.empty")}</p>
            return (
              <>
                <div className="table-wrap"><table className="table">
                  <thead><tr><th></th><th>{t("sim.rasd")}</th><th>{t("sim.baseline")}</th></tr></thead>
                  <tbody>
                    {([["sim.precision", "precision"], ["sim.recall", "recall"], ["sim.fpr", "fpr"], ["sim.accuracy", "routing_accuracy"]] as const).map(([label, key]) => (
                      <tr key={key}>
                        <td>{t(label)}</td>
                        <td className="mono">{fmtPct(metric(rasd, key) ?? null)}</td>
                        <td className="mono muted">{fmtPct(metric(base, key) ?? null)}</td>
                      </tr>
                    ))}
                    <tr><td>{t("sim.workload")}</td><td className="mono">{fmtNum(metric(rasd, "review_workload") ?? null)}</td><td className="mono muted">{fmtNum(metric(base, "review_workload") ?? null)}</td></tr>
                    <tr><td>{t("sim.burden")}</td><td className="mono">{fmtNum(metric(rasd, "false_alert_burden") ?? null)}</td><td className="mono muted">{fmtNum(metric(base, "false_alert_burden") ?? null)}</td></tr>
                    <tr><td>n</td><td className="mono">{fmtNum(rasd.n)}</td><td className="mono muted">{fmtNum(base?.n ?? null)}</td></tr>
                  </tbody>
                </table></div>
                <h3>{t("sim.by_family")}</h3>
                <div className="table-wrap" style={{ maxHeight: 280, overflowY: "auto" }}><table className="table">
                  <thead><tr><th>{t("sim.by_family")}</th><th>n</th><th>{t("sim.recall")}</th><th>{t("sim.rasd")}</th></tr></thead>
                  <tbody>
                    {q.data!.results.filter((r) => r.scope.startsWith("family:") && r.system === "rasd").map((r) => (
                      <tr key={r.id}><td>{r.scope.replace("family:", "")}</td><td className="mono">{fmtNum(r.n)}</td>
                        <td className="mono">{fmtPct(metric(r, "recall") ?? null)}</td><td className="mono">{fmtNum(r.tp)}/{fmtNum(r.tp + r.fn)}</td></tr>
                    ))}
                  </tbody>
                </table></div>
                {Object.keys(q.data!.run.hardware ?? {}).length > 0 && (
                  <details>
                    <summary className="muted small">{t("sim.hardware")}</summary>
                    <pre className="mono small" style={{ direction: "ltr" }}>{JSON.stringify(q.data!.run.hardware, null, 2)}</pre>
                  </details>
                )}
              </>
            )
          })()}
          <p className="small" style={{ color: "var(--warning)" }}><Icon name="alert" size={13} /> {q.data!.disclaimer}</p>
        </>
      )}
    </Dialog>
  )
}

// ----------------------------------------------------------------- system health

export function HealthPage() {
  const { t, fmtNum } = useI18n()
  const { can } = useAuth()
  const qc = useQueryClient()
  const q = useQuery({
    queryKey: ["health"],
    queryFn: () => api<{
      stats: { metric: string; label: string; value: number }[]
      rate_limiter: string
      analysis_latency_ms_7d: { p50: number | null; p95: number | null; runs: number }
      dead_letter_jobs: number
      engine_version: string
      agent_versions: Record<string, string>
      environment: string
      external_llm_enabled: boolean
      antivirus: boolean
    }>("/system/health"),
    refetchInterval: 15_000,
  })
  const jobsQ = useQuery({ queryKey: ["/jobs", { status: "dead" }], queryFn: () => api<{ items: { id: string; kind: string; last_error: string | null; attempts: number }[] }>("/jobs?status=dead&limit=20"), enabled: can("jobs.retry") })
  if (q.isLoading) return <Loading rows={6} />
  if (q.error) return <ErrorState error={q.error} onRetry={() => q.refetch()} />
  const d = q.data!
  const group = (m: string) => d.stats.filter((s) => s.metric === m)
  return (
    <>
      <PageHead title={t("health.title")} sub={t("health.sub")} />
      <div className="grid g4">
        <div className="card raised stat"><span className="label">{t("health.latency")} p50</span><span className="value">{d.analysis_latency_ms_7d.p50 != null ? `${fmtNum(d.analysis_latency_ms_7d.p50, 1)} ms` : "—"}</span><span className="hint">{fmtNum(d.analysis_latency_ms_7d.runs)} {t("sim.runs")}</span></div>
        <div className="card raised stat"><span className="label">{t("health.latency")} p95</span><span className="value">{d.analysis_latency_ms_7d.p95 != null ? `${fmtNum(d.analysis_latency_ms_7d.p95, 1)} ms` : "—"}</span></div>
        <div className="card raised stat"><span className="label">{t("health.dead")}</span><span className="value" style={d.dead_letter_jobs ? { color: "var(--critical)" } : undefined}>{fmtNum(d.dead_letter_jobs)}</span></div>
        <div className="card raised stat"><span className="label">{t("health.sessions")}</span><span className="value">{fmtNum(group("active_sessions")[0]?.value ?? 0)}</span></div>
      </div>
      <div className="grid g2">
        <Card title={t("health.jobs")}>
          <div className="col" style={{ gap: 6 }}>
            {group("jobs").map((s, i) => (
              <div key={i} className="row small"><span className="mono">{s.label}</span><span className="right mono">{fmtNum(s.value)}</span></div>
            ))}
            <div className="row small"><span>{t("health.oldest")}</span><span className="right mono">{fmtNum(group("oldest_queued_seconds")[0]?.value ?? 0, 1)}</span></div>
          </div>
        </Card>
        <Card title={t("dq.staleness")}>
          <div className="col" style={{ gap: 6 }}>
            {group("source_staleness_hours").map((s, i) => (
              <div key={i} className="row small"><span>{s.label}</span><span className="right mono">{s.value < 0 ? "—" : fmtNum(s.value, 1)}</span></div>
            ))}
          </div>
        </Card>
        <Card title={t("pol.engine")}>
          <KV items={[
            [t("pol.engine"), d.engine_version],
            ...Object.entries(d.agent_versions).map(([k, v]) => [t(`agent.${k}`), v] as [string, string]),
            ["environment", d.environment],
            [t("health.rate_limiter"), d.rate_limiter],
            [t("health.antivirus"), d.antivirus ? t("health.enabled") : t("health.not_configured")],
            [t("health.llm"), d.external_llm_enabled ? t("health.enabled") : t("health.disabled")],
          ]} />
        </Card>
        {can("jobs.retry") && (
          <Card title={t("health.dead")}>
            {!jobsQ.data?.items.length ? <p className="muted small">{t("common.empty")}</p> : (
              <div className="list">
                {jobsQ.data.items.map((j) => (
                  <div key={j.id} className="list-item">
                    <Icon name="alert" />
                    <span className="col" style={{ gap: 2 }}>
                      <span className="mono small">{j.kind}</span>
                      <span className="faint small">{(j.last_error ?? "").slice(0, 100)}</span>
                    </span>
                    <button className="btn sm right" onClick={async () => {
                      try { await api(`/jobs/${j.id}/retry`, { method: "POST" }); toast(t("common.queued")); qc.invalidateQueries({ queryKey: ["/jobs", { status: "dead" }] }) }
                      catch (e) { toast(errorMessage(t, e), true) }
                    }}><Icon name="refresh" />{t("health.retry")}</button>
                  </div>
                ))}
              </div>
            )}
          </Card>
        )}
      </div>
    </>
  )
}
