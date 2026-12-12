/* eslint-disable @typescript-eslint/no-explicit-any */
// Browser-only stand-in for the RASD API, used by the GitHub Pages demo build (VITE_DEMO=1).
//
// Every record it serves was produced by the real engine and recorded through the real API
// (backend/scripts/export_demo.py). On top of that recording it re-applies, in the browser, the
// rules the server enforces: permissions per role, case visibility, the case state machine,
// separation of duties, committee quorum, branch-officer minimum-necessary views and an audit trail.
// Changes are kept in sessionStorage, so they survive signing out, signing in as another role and
// reloading, and vanish when the tab is closed (or on "Reset demo"). Anything that needs the server — the
// analysis engine, uploads, ingestion, benchmark runs — answers with a clear "not in the demo" error.

import { ApiError } from "../api/client"

type Any = any
const BASE = import.meta.env.BASE_URL
const DAY = 86_400_000

// ------------------------------------------------------------------ data loading

async function fetchJson(path: string): Promise<Any> {
  const res = await fetch(BASE + path)
  if (!res.ok) throw new ApiError(503, "demo_data_unavailable", `Could not load ${path}`)
  const buf = new Uint8Array(await res.arrayBuffer())
  // Gzip magic bytes: decompress ourselves. Otherwise the host already decoded it.
  if (buf[0] === 0x1f && buf[1] === 0x8b) {
    const stream = new Blob([buf]).stream().pipeThrough(new DecompressionStream("gzip"))
    return JSON.parse(await new Response(stream).text())
  }
  return JSON.parse(new TextDecoder().decode(buf))
}

let core: Any = null
let corePromise: Promise<Any> | null = null
const shards: Record<string, Promise<Any>> = {}
let startedAt = 0 // wall-clock moment the demo clock started; kept across reloads in this tab
let dirty = false

const SESSION_KEY = "rasd.demo.user"
const STATE_KEY = "rasd.demo.state.v1"
const CLOCK_KEY = "rasd.demo.clock.v1"

function loadCore(): Promise<Any> {
  if (!corePromise) {
    corePromise = fetchJson("demo-data/core.json.gz").then((c) => {
      core = c
      startedAt = Number(sessionStorage.getItem(CLOCK_KEY)) || Date.now()
      sessionStorage.setItem(CLOCK_KEY, String(startedAt))
      init()
      return c
    })
  }
  return corePromise
}

function shard(cid: string): Promise<Any> {
  const p = cid[0]
  if (!shards[p]) {
    shards[p] = fetchJson(`demo-data/customers-${p}.json.gz`).then((data) => {
      // re-apply context-event decisions made earlier in this tab
      for (const bundle of Object.values<Any>(data))
        for (const ce of bundle.customer_details.context_events) if (S.ctx[ce.id]) Object.assign(ce, S.ctx[ce.id])
      return data
    })
  }
  return shards[p]
}

async function customerBundle(cid: string): Promise<Any> {
  if (!S.customers.has(cid)) throw new ApiError(404, "not_found", "customer not found")
  const s = await shard(cid)
  const b = s[cid]
  if (!b) throw new ApiError(404, "not_found", "customer not found")
  return b
}

// ------------------------------------------------------------------ clock & helpers

// The recording has fixed timestamps; the demo clock starts at the moment of recording and moves
// forward in real time, so SLA deadlines and "overdue" flags keep their meaning.
function now(): Date {
  return new Date(new Date(core.meta.captured_at).getTime() + (Date.now() - startedAt))
}
const iso = () => now().toISOString()
const uid = () => crypto.randomUUID()
const clone = <T>(x: T): T => structuredClone(x)

function err(status: number, code: string, message: string, details?: unknown): never {
  throw new ApiError(status, code, message, undefined, details)
}
const notFound = (what = "resource") => err(404, "not_found", `${what} not found`)
const unavailable = () =>
  err(501, "demo_unavailable", "This action needs the RASD server and is not available in the browser demo")

function reasonOf(r: unknown, min = 5): string {
  const s = String(r ?? "").trim()
  if (s.length < min) err(422, "reason_required", "A reason of at least 5 characters is required")
  return s
}

// ------------------------------------------------------------------ state

const S = {
  user: null as Any,
  customers: new Map<string, Any>(),
  cases: new Map<string, Any>(), // id -> case detail (mutable)
  alerts: [] as Any[],
  vrs: new Map<string, Any>(), // id -> { request, responses }
  reports: new Map<string, Any>(), // id -> { report, version, versions:[full versions] }
  identity: [] as Any[],
  snapshots: [] as Any[],
  trade: [] as Any[],
  quality: [] as Any[],
  policies: [] as Any[],
  policyDetails: {} as Record<string, Any>,
  audit: [] as Any[],
  users: [] as Any[],
  notifications: {} as Record<string, Any[]>, // user id -> items
  extraMe: {} as Record<string, Any>,
  ctx: {} as Record<string, Any>, // context-event decisions, applied when their shard loads
}

/** Persist everything that can change, so the demo survives sign-out (which reloads) and reloads. */
function save(): void {
  const state = {
    captured_at: core.meta.captured_at, cases: [...S.cases], alerts: S.alerts, vrs: [...S.vrs], reports: [...S.reports],
    identity: S.identity, snapshots: S.snapshots, trade: S.trade, quality: S.quality, policies: S.policies,
    audit: S.audit, users: S.users, notifications: S.notifications, extraMe: S.extraMe, ctx: S.ctx,
  }
  try {
    sessionStorage.setItem(STATE_KEY, JSON.stringify(state))
  } catch {
    console.warn("RASD demo: browser storage is full; changes will not survive a reload")
  }
}

function restore(): void {
  const raw = sessionStorage.getItem(STATE_KEY)
  if (!raw) return
  try {
    const st = JSON.parse(raw)
    if (st.captured_at !== core.meta.captured_at) return // recorded data changed since; start fresh
    S.cases = new Map(st.cases)
    S.vrs = new Map(st.vrs)
    S.reports = new Map(st.reports)
    Object.assign(S, { alerts: st.alerts, identity: st.identity, snapshots: st.snapshots, trade: st.trade, quality: st.quality,
      policies: st.policies, audit: st.audit, users: st.users, notifications: st.notifications, extraMe: st.extraMe, ctx: st.ctx })
  } catch {
    sessionStorage.removeItem(STATE_KEY)
  }
}

/** Forget every change made in this tab and start again from the recording. */
export function resetDemo(): void {
  for (const k of [STATE_KEY, CLOCK_KEY, SESSION_KEY]) sessionStorage.removeItem(k)
}

function init(): void {
  for (const c of core.customers) S.customers.set(c.id, c)
  for (const [id, d] of Object.entries(core.case_details)) S.cases.set(id, clone(d))
  S.alerts = clone(core.alerts)
  for (const [id, d] of Object.entries<Any>(core.verification_details)) S.vrs.set(id, clone(d))
  for (const [id, d] of Object.entries<Any>(core.report_details)) {
    const rep = clone(d)
    rep.fullVersions = [rep.version] // older version bodies were not recorded; only the current one
    S.reports.set(id, rep)
  }
  S.identity = clone(core.identity_candidates)
  S.snapshots = clone(core.behavior_snapshots)
  S.trade = clone(core.trade_records)
  S.quality = clone(core.quality_issues)
  S.policies = clone(core.policies.items)
  S.policyDetails = clone(core.policy_details)
  S.audit = clone(core.audit).sort((a: Any, b: Any) => a.id - b.id)
  S.users = clone(core.users)
  for (const [uname, n] of Object.entries<Any>(core.notifications)) {
    const me = core.me[uname]
    if (me) S.notifications[me.id] = clone(n.items)
  }
  restore()
  const saved = sessionStorage.getItem(SESSION_KEY)
  if (saved) S.user = meFor(saved)
}

function meFor(username: string): Any | null {
  return core.me[username] ?? S.extraMe[username] ?? null
}

// ------------------------------------------------------------------ auth & permissions

function me(): Any {
  if (!S.user) err(401, "unauthenticated", "Authentication required")
  return S.user
}
const can = (p: string) => !!S.user && S.user.permissions.includes(p)
function need(...perms: string[]): Any {
  const u = me()
  const missing = perms.filter((p) => !u.permissions.includes(p))
  if (missing.length) err(403, "permission_denied", "Missing permission", { required: missing })
  return u
}
function needAny(...perms: string[]): Any {
  const u = me()
  if (!perms.some((p) => u.permissions.includes(p))) err(403, "permission_denied", "Missing permission", { required_any: perms })
  return u
}

function userRow(id: string | null | undefined): Any | undefined {
  return id ? S.users.find((u) => u.id === id) : undefined
}
const userName = (id: string | null | undefined) => userRow(id)?.display_name ?? null
const usersWithRole = (role: string) => S.users.filter((u) => u.active && u.roles.includes(role))

// ------------------------------------------------------------------ audit (hash-chained in the browser)

async function sha256(text: string): Promise<string> {
  const d = await crypto.subtle.digest("SHA-256", new TextEncoder().encode(text))
  return Array.from(new Uint8Array(d), (b) => b.toString(16).padStart(2, "0")).join("")
}

function auditBody(e: Any): string {
  return JSON.stringify([e.id, e.occurred_at, e.actor_name, e.action, e.resource_type, e.resource_id, e.outcome, e.reason, e.change_summary])
}

async function audit(action: string, resourceType: string, resourceId: unknown, opts: { reason?: string | null; changes?: Any; outcome?: string } = {}) {
  const u = S.user
  const last = S.audit[S.audit.length - 1]
  const e: Any = {
    id: (last?.id ?? 0) + 1, occurred_at: iso(), actor_id: u?.id ?? null, actor_name: u?.username ?? null,
    actor_roles: u?.roles ?? [], action, resource_type: resourceType,
    resource_id: resourceId == null ? null : String(resourceId), outcome: opts.outcome ?? "success",
    reason: opts.reason ?? null, correlation_id: uid().replace(/-/g, ""), ip: "browser-demo",
    change_summary: opts.changes ?? {}, prev_hash: last?.hash ?? null, browser: true,
  }
  e.hash = await sha256((e.prev_hash ?? "") + auditBody(e))
  S.audit.push(e)
  dirty = true
}

// ------------------------------------------------------------------ notifications

function notify(userIds: (string | null | undefined)[], kind: string, titleKey: string, params: Any, link: string) {
  for (const id of new Set(userIds.filter(Boolean) as string[])) {
    ;(S.notifications[id] ??= []).unshift({ id: uid(), user_id: id, kind, title_key: titleKey, params, link, read_at: null, created_at: iso() })
  }
}

// ------------------------------------------------------------------ paging

function pageOf(rows: Any[], q: URLSearchParams, sorts: Record<string, (r: Any) => unknown>, def: string) {
  const limit = Math.min(200, Math.max(1, Number(q.get("limit") ?? 50)))
  let offset = 0
  const cur = q.get("cursor")
  if (cur) {
    try { offset = Math.max(0, Number(atob(cur.replace(/-/g, "+").replace(/_/g, "/")))) } catch { err(422, "invalid_cursor", "Cursor is not valid") }
  }
  const sort = q.get("sort") || def
  const desc = sort.startsWith("-")
  const key = sort.replace(/^-/, "")
  const f = sorts[key]
  if (!f) err(422, "invalid_sort", `Cannot sort by ${key}`, { allowed: Object.keys(sorts).sort() })
  const sorted = [...rows].sort((a, b) => {
    const x = f(a), y = f(b)
    if (x == null && y != null) return 1 // nulls last, either direction
    if (y == null && x != null) return -1
    if (x != null && y != null && x !== y) return (x < y ? -1 : 1) * (desc ? -1 : 1)
    return String(a.id).localeCompare(String(b.id)) // deterministic tie-breaker, as on the server
  })
  const items = sorted.slice(offset, offset + limit)
  const next = offset + limit
  return { items, total: rows.length, limit, next_cursor: next < rows.length ? btoa(String(next)) : null }
}

const PRIORITY_RANK = ["urgent", "priority_review", "routine_review", "verification_needed", "monitor"]
const prioRank = (p: string) => { const i = PRIORITY_RANK.indexOf(p); return i < 0 ? 99 : i }
const statusParam = (q: URLSearchParams, def: string | null) => {
  if (!q.has("status")) return def
  const v = q.get("status")
  return v === "" || v === "all" ? null : v
}

// ------------------------------------------------------------------ cases

type Transition = { sources: string[]; target: string; perm: string; ownerOnly?: boolean; reason?: boolean }
const TRANSITIONS: Record<string, Transition> = {
  triage: { sources: ["new", "reopened"], target: "triaged", perm: "cases.assign", reason: false },
  assign: { sources: ["new", "triaged", "reopened", "assigned", "under_review"], target: "assigned", perm: "cases.assign" },
  start_review: { sources: ["assigned"], target: "under_review", perm: "cases.work", ownerOnly: true, reason: false },
  request_reanalysis: { sources: ["under_review"], target: "reanalysis", perm: "cases.work", ownerOnly: true },
  propose_closure: { sources: ["under_review"], target: "manager_review", perm: "cases.work", ownerOnly: true },
  return_to_analyst: { sources: ["manager_review", "committee_review"], target: "under_review", perm: "cases.approve" },
  approve_closure: { sources: ["manager_review"], target: "closed", perm: "cases.approve" },
  escalate_to_committee: { sources: ["manager_review"], target: "committee_review", perm: "cases.approve" },
  finalize_committee: { sources: ["committee_review"], target: "closed", perm: "cases.approve" },
  reopen: { sources: ["closed"], target: "reopened", perm: "cases.approve" },
}
const OUTCOMES = ["escalated", "insufficient_information", "no_further_action", "referred_for_reporting"]

function isAssigned(d: Any, userId: string, roles = ["owner", "reviewer", "committee"]) {
  return d.assignments.some((a: Any) => a.active !== false && a.user_id === userId && roles.includes(a.assignment_role))
}
function canView(d: Any): boolean {
  if (can("cases.read_all")) return true
  return can("cases.read_assigned") && (d.case.owner_id === S.user.id || isAssigned(d, S.user.id))
}
function caseFor(id: string): Any {
  const d = S.cases.get(id)
  if (!d || !canView(d)) notFound("case") // 404 rather than 403: existence is not disclosed
  return d
}
function overdue(c: Any) { return c.status !== "closed" && !!c.sla_due_at && new Date(c.sla_due_at) < now() }

function caseRow(d: Any): Any {
  const c = d.case
  const cust = S.customers.get(c.customer_id)
  return {
    id: c.id, reference: c.reference, status: c.status, priority: c.priority, categories: c.categories,
    opened_at: c.opened_at, sla_due_at: c.sla_due_at, outcome: c.outcome, proposed_outcome: c.proposed_outcome,
    owner_id: c.owner_id, customer_id: c.customer_id, closed_at: c.closed_at, lock_version: c.lock_version,
    customer_name: cust?.display_name, customer_name_ar: cust?.display_name_ar, owner_name: userName(c.owner_id),
    overdue: overdue(c),
  }
}

function allowedActions(d: Any): string[] {
  const c = d.case
  const out: string[] = []
  for (const [name, t] of Object.entries(TRANSITIONS)) {
    if (!t.sources.includes(c.status) || !can(t.perm)) continue
    if (t.ownerOnly && c.owner_id !== S.user.id) continue
    if ((name === "approve_closure" || name === "finalize_committee") && [c.proposed_by, c.owner_id].includes(S.user.id)) continue
    out.push(name)
  }
  if (c.status === "under_review" && c.owner_id === S.user.id && can("verification.request")) out.push("request_verification")
  if (c.status === "committee_review" && can("committee.decide") && isAssigned(d, S.user.id, ["committee"])) out.push("committee_decide")
  return out
}

function accountTime(c: Any) {
  const elapsed = Math.max(0, (now().getTime() - new Date(c.status_changed_at).getTime()) / 1000)
  if (c.status === "awaiting_verification") c.external_wait_seconds += elapsed
  else if (c.status === "reanalysis") c.machine_seconds += elapsed
  else if (c.status !== "new" && c.status !== "closed") c.human_seconds += elapsed
}

function move(d: Any, target: string, actorId: string | null, event: string, reason: string | null, data: Any) {
  const c = d.case
  accountTime(c)
  const from = c.status
  c.status = target
  c.status_changed_at = iso()
  if (target === "closed") c.closed_at = iso()
  c.lock_version += 1
  d.events.push({ id: uid(), case_id: c.id, event_type: event, from_status: from, to_status: target, actor_id: actorId,
    actor_name: actorId ? userName(actorId) : "system", reason, data, created_at: iso() })
}

function systemMove(d: Any, name: string, data: Any = {}): boolean {
  const map: Record<string, [string[], string]> = {
    await_verification: [["under_review", "assigned"], "awaiting_verification"],
    verification_resolved: [["awaiting_verification"], "reanalysis"],
    reanalysis_complete: [["reanalysis"], "under_review"],
  }
  const [src, target] = map[name]
  if (!src.includes(d.case.status)) return false
  move(d, target, null, name, null, data)
  return true
}

const DEMO_REANALYSIS = { note: "In the browser demo re-analysis is not executed; the engine runs on the RASD server." }

async function transition(id: string, body: Any) {
  needAny("cases.work", "cases.assign", "cases.approve")
  const d = caseFor(id)
  const c = d.case
  const t = TRANSITIONS[body.action]
  if (!t) err(422, "unknown_transition", `Unknown transition ${body.action}`, { allowed: Object.keys(TRANSITIONS).sort() })
  const expected = body.expected_version
  if (expected == null) err(422, "version_required", "Send expected_version to avoid overwriting concurrent changes")
  if (expected !== c.lock_version) err(409, "version_conflict", "The case was changed by someone else; reload and retry", { current_version: c.lock_version })
  if (!can(t.perm)) {
    await audit(`case.${body.action}`, "case", id, { outcome: "denied", reason: "missing permission" })
    err(403, "permission_denied", "You do not have permission for this case action")
  }
  if (!t.sources.includes(c.status)) err(409, "invalid_transition", `Cannot ${body.action} a case in status ${c.status}`, { status: c.status, allowed_from: t.sources })
  if (t.ownerOnly && c.owner_id !== S.user.id) {
    await audit(`case.${body.action}`, "case", id, { outcome: "denied", reason: "not case owner" })
    err(403, "not_case_owner", "Only the assigned analyst can do this")
  }
  const r = t.reason === false ? (body.reason || null) : reasonOf(body.reason)
  const data: Any = {}
  const name = body.action

  if (name === "assign") {
    const assignee = userRow(body.assignee_id)
    if (!assignee || !assignee.roles.some((x: string) => x === "analyst" || x === "senior_analyst")) err(422, "invalid_assignee", "Cases can only be assigned to analysts")
    for (const a of d.assignments) if (a.assignment_role === "owner") a.active = false
    d.assignments.push({ id: uid(), case_id: id, user_id: assignee.id, assignment_role: "owner", assigned_by: S.user.id, active: true, user_name: assignee.display_name, created_at: iso() })
    c.owner_id = assignee.id
    data.assignee_id = assignee.id
    notify([assignee.id], "case_assigned", "notif.case_assigned", { reference: c.reference }, `/cases/${id}`)
  } else if (name === "triage" && body.priority) {
    if (!["verification_needed", "routine_review", "priority_review", "urgent"].includes(body.priority)) err(422, "invalid_priority", "Unknown priority")
    data.priority = { from: c.priority, to: body.priority }
    c.priority = body.priority
  } else if (name === "propose_closure") {
    if (!OUTCOMES.includes(body.outcome)) err(422, "invalid_outcome", "Choose a closure outcome", { allowed: OUTCOMES })
    c.proposed_outcome = body.outcome
    c.proposed_by = S.user.id
    data.proposed_outcome = body.outcome
    notify(usersWithRole("compliance_manager").map((u) => u.id), "case_for_approval", "notif.case_for_approval", { reference: c.reference }, `/cases/${id}`)
  } else if (name === "approve_closure" || name === "finalize_committee") {
    if (c.proposed_by === S.user.id || c.owner_id === S.user.id) {
      await audit(`case.${name}`, "case", id, { outcome: "denied", reason: "self-approval" })
      err(403, "self_approval", "You cannot approve a decision you proposed")
    }
    const outcome = body.outcome || c.proposed_outcome
    if (!OUTCOMES.includes(outcome)) err(422, "invalid_outcome", "Choose a closure outcome", { allowed: OUTCOMES })
    if (name === "finalize_committee") {
      const quorum = Number(body.quorum || 2)
      if (d.committee_decisions.length < quorum) err(409, "quorum_not_met", `${d.committee_decisions.length} of ${quorum} committee decisions recorded`)
    }
    if (outcome !== c.proposed_outcome) data.override = { proposed: c.proposed_outcome, final: outcome }
    c.outcome = outcome
    c.decision_reason = r
    data.outcome = outcome
    for (const a of S.alerts) if (a.case_id === id && a.source === "rasd") a.status = "closed"
  } else if (name === "escalate_to_committee") {
    const allowed = new Set(usersWithRole("committee_member").map((u) => u.id))
    const members: string[] = body.committee_member_ids ?? []
    if (members.length < 2 || !members.every((m) => allowed.has(m))) err(422, "invalid_committee", "Select at least two committee members")
    for (const m of members) d.assignments.push({ id: uid(), case_id: id, user_id: m, assignment_role: "committee", assigned_by: S.user.id, active: true, user_name: userName(m), created_at: iso() })
    c.committee_required = true
    data.committee = members
    notify(members, "committee_review", "notif.committee_review", { reference: c.reference }, `/cases/${id}`)
  } else if (name === "reopen") {
    c.outcome = c.proposed_outcome = c.proposed_by = c.closed_at = null
    c.sla_due_at = new Date(now().getTime() + 2 * DAY).toISOString()
  } else if (name === "return_to_analyst") {
    notify([c.owner_id], "case_returned", "notif.case_returned", { reference: c.reference }, `/cases/${id}`)
  }
  const before = c.status
  move(d, t.target, S.user.id, name, r, data)
  if (name === "request_reanalysis") systemMove(d, "reanalysis_complete", DEMO_REANALYSIS)
  await audit(`case.${name}`, "case", id, { reason: r, changes: { from: before, to: t.target, ...data } })
  return { id, status: c.status, lock_version: c.lock_version }
}

function caseDetailView(d: Any): Any {
  const out = clone(d)
  out.case.overdue = overdue(d.case)
  out.case.owner_name = userName(d.case.owner_id)
  out.allowed_actions = allowedActions(d)
  out.verification_requests = [...S.vrs.values()].filter((v) => v.request.case_id === d.case.id).map((v) => v.request)
  out.reports = [...S.reports.values()].filter((r) => r.report.case_id === d.case.id).map((r) => r.report)
  out.alerts = S.alerts.filter((a) => a.case_id === d.case.id)
  out.outcomes = OUTCOMES
  return out
}

// ------------------------------------------------------------------ verification

function branchView(v: Any): Any {
  const r = v.request
  const cust = S.customers.get(r.customer_id)
  // Minimum necessary: no risk, no score, no case, no report.
  return {
    id: r.id, reference: r.reference, status: r.status, due_at: r.due_at,
    customer: { external_id: cust?.external_id, display_name: cust?.display_name, display_name_ar: cust?.display_name_ar, branch_code: cust?.branch_code },
    requested_fields: r.requested_fields, requested_documents: r.requested_documents, instructions: r.instructions,
    reason_code: r.reason_code, overdue: r.status === "open" && new Date(r.due_at) < now(),
  }
}

function nextRef(prefix: string, existing: string[]): string {
  const year = now().getUTCFullYear()
  const n = existing.map((x) => Number(x.split("-").pop())).filter(Number.isFinite)
  return `${prefix}-${year}-${String((n.length ? Math.max(...n) : 999) + 1).padStart(6, "0")}`
}

// ------------------------------------------------------------------ reports

function buildReportContent(d: Any): [Any, string[]] {
  const cust = S.customers.get(d.case.customer_id)
  const facts: Any[] = [{ key: "report.fact.customer", params: { external_id: cust?.external_id, type: cust?.entity_type } }]
  const indicators: Any[] = [], counter: Any[] = [], missing: Any[] = []
  const refs = new Set<string>()
  for (const r of d.agent_results ?? []) {
    for (const s of r.signals ?? []) {
      const e = { code: s.code, agent: r.agent, params: s.params ?? {}, evidence_ids: s.evidence_ids ?? [], verification_state: s.verification_state }
      e.evidence_ids.forEach((x: string) => refs.add(x))
      if (s.direction === "opposing") counter.push(e)
      else if (s.kind === "risk") indicators.push(e)
      else if (s.kind === "quality" || s.kind === "info") missing.push(e)
    }
    for (const m of r.missing_fields ?? []) missing.push({ code: "missing_field", agent: r.agent, params: { field: m }, evidence_ids: [] })
  }
  const a = d.assessment
  return [{
    kind_notice: "DRAFT - for internal review only. Not submitted to any authority. Indicators are hypotheses requiring human assessment and are not findings of wrongdoing.",
    case: { reference: d.case.reference, status: d.case.status, priority: d.case.priority },
    assessment: { id: a?.id ?? null, route: a?.route ?? null, risk_indicator_score: a?.risk_indicator_score ?? null, evidence_sufficiency: a?.evidence_sufficiency ?? null, policy_version: a?.policy_version ?? null },
    facts, indicators, counter_evidence: counter, missing_evidence: missing, analyst_narrative: "", generated_at: iso(),
  }, [...refs].sort()]
}

function reportFor(id: string): Any {
  const r = S.reports.get(id)
  if (!r) notFound("report")
  caseFor(r.report.case_id)
  return r
}

function reportRow(r: Any): Any {
  const d = S.cases.get(r.report.case_id)
  return { ...r.report, case_reference: d?.case.reference, author_name: userName(r.report.author_id) }
}

function exportReport(r: Any, fmt: string): { data: string; type: string; name: string } {
  const v = r.version
  const c = v.content
  const doc = { reference: r.report.reference, kind: r.report.kind, version: v.version, approved_at: r.report.approved_at,
    evidence_refs: v.evidence_refs, content: c, submitted_externally: false }
  if (fmt === "json") return { data: JSON.stringify(doc, null, 2), type: "application/json", name: `${r.report.reference}-v${v.version}.json` }
  const lines = [`# ${r.report.reference} (${r.report.kind})`, "", `> ${c.kind_notice}`, "", `Case ${c.case.reference} - priority ${c.case.priority}`, "", "## Facts",
    ...c.facts.map((f: Any) => `- ${f.key}: ${JSON.stringify(f.params ?? {})} [evidence: ${(f.evidence_ids ?? []).join(", ") || "profile"}]`),
    "", "## Indicators (hypotheses for human assessment)",
    ...(c.indicators.length ? c.indicators.map((i: Any) => `- ${i.code} (${i.agent}) [evidence: ${i.evidence_ids.join(", ")}]`) : ["- none"]),
    "", "## Counter-evidence", ...(c.counter_evidence.length ? c.counter_evidence.map((i: Any) => `- ${i.code} [evidence: ${i.evidence_ids.join(", ")}]`) : ["- none"]),
    "", "## Missing evidence", ...(c.missing_evidence.length ? c.missing_evidence.map((i: Any) => `- ${i.code}: ${JSON.stringify(i.params ?? {})}`) : ["- none"]),
    "", "## Analyst narrative", c.analyst_narrative || "_(empty)_", ""]
  return { data: lines.join("\n"), type: "text/markdown; charset=utf-8", name: `${r.report.reference}-v${v.version}.md` }
}

// ------------------------------------------------------------------ dashboard

function dashboard(): Any {
  const u = need("dashboard.read")
  const count = <T>(rows: T[], key: (r: T) => string | null | undefined) =>
    rows.reduce<Record<string, number>>((m, r) => { const k = key(r) ?? "unscored"; m[k] = (m[k] ?? 0) + 1; return m }, {})
  const cs = [...S.cases.values()].map((d) => d.case)
  const vrs = [...S.vrs.values()].map((v) => v.request)
  const t30 = now().getTime() - 30 * DAY
  return {
    as_of: iso(), analysis_as_of: core.meta.analysis_as_of, customers: S.customers.size,
    routes: count(core.customers, (c: Any) => c.route), priorities: count(core.customers, (c: Any) => c.latest_priority),
    cases_by_status: count(cs, (c: Any) => c.status), cases_overdue: cs.filter(overdue).length,
    my_open_cases: cs.filter((c: Any) => c.owner_id === u.id && c.status !== "closed").length,
    alerts_open_by_priority: count(S.alerts.filter((a) => a.status === "open"), (a: Any) => a.priority),
    alerts_by_category: count(S.alerts.filter((a) => a.status === "open" || a.status === "in_case"), (a: Any) => a.category),
    verification_open: vrs.filter((v) => v.status === "open").length,
    verification_overdue: vrs.filter((v) => v.status === "open" && new Date(v.due_at) < now()).length,
    quality_open_by_severity: count(S.quality.filter((q) => !["resolved", "waived"].includes(q.status)), (q: Any) => q.severity),
    last_analysis_at: core.customers.reduce((m: string, c: Any) => (c.last_analyzed_at > m ? c.last_analyzed_at : m), ""),
    closed_last_30_days: count(cs.filter((c: Any) => c.status === "closed" && c.closed_at && new Date(c.closed_at).getTime() > t30), (c: Any) => c.outcome ?? "none"),
    dataset: core.meta.dataset, is_synthetic: true,
  }
}

// ------------------------------------------------------------------ router

type Handler = (m: RegExpMatchArray, q: URLSearchParams, body: Any) => Promise<Any> | Any
const routes: [string, RegExp, Handler][] = []
const on = (method: string, pattern: string, h: Handler) =>
  routes.push([method, new RegExp("^" + pattern.replace(/:([a-z]+)/g, "([^/]+)") + "$"), h])

// auth -------------------------------------------------------------
on("POST", "/auth/login", async (_m, _q, b) => {
  const name = String(b?.username ?? "").trim().toLowerCase()
  const user = meFor(name)
  if (!user || b?.password !== "demo") err(401, "invalid_credentials", "Invalid username or password")
  S.user = user
  sessionStorage.setItem(SESSION_KEY, name)
  await audit("auth.login", "user", user.id)
  return { mfa_required: false, csrf_token: "demo" }
})
on("POST", "/auth/logout", async () => { if (S.user) await audit("auth.logout", "user", S.user.id); S.user = null; sessionStorage.removeItem(SESSION_KEY); return { ok: true } })
on("GET", "/auth/me", () => clone(me()))
on("POST", "/auth/password", () => { me().must_change_password = false; return { ok: true, csrf_token: "demo" } })
on("POST", "/auth/mfa/setup", () => unavailable())
on("POST", "/auth/mfa/enable", () => unavailable())
on("POST", "/auth/mfa/verify", () => unavailable())
on("GET", "/tenant", () => { me(); return clone(core.tenant) })

// overview ---------------------------------------------------------
on("GET", "/dashboard", () => dashboard())
on("GET", "/notifications", (_m, q) => {
  const items = S.notifications[me().id] ?? []
  const list = q.get("unread_only") === "true" ? items.filter((n) => !n.read_at) : items
  return { items: list.slice(0, 100), unread: items.filter((n) => !n.read_at).length }
})
on("POST", "/notifications/read", (_m, _q, ids) => {
  const items = S.notifications[me().id] ?? []
  let n = 0
  for (const x of items) if (!x.read_at && (!ids?.length || ids.includes(x.id))) { x.read_at = iso(); n++ }
  dirty = dirty || n > 0
  return { updated: n }
})

// customers --------------------------------------------------------
on("GET", "/customers", (_m, q) => {
  need("customers.read")
  let rows: Any[] = core.customers
  const term = (q.get("q") ?? "").trim().toLowerCase()
  if (term) rows = rows.filter((c) => c.external_id.toLowerCase() === term || c.display_name.toLowerCase().includes(term) || (c.display_name_ar ?? "").includes(term))
  for (const [p, f] of [["priority", "latest_priority"], ["route", "route"], ["review_status", "review_status"], ["branch", "branch_code"], ["entity_type", "entity_type"]] as const) {
    const v = q.get(p)
    if (v) rows = rows.filter((c) => c[f] === v)
  }
  return pageOf(rows, q, { name: (c) => c.display_name, score: (c) => c.risk_indicator_score, quality: (c) => c.quality_score,
    analyzed: (c) => c.last_analyzed_at, external_id: (c) => c.external_id }, "-score")
})
on("GET", "/customers/:id", async (m) => {
  need("customers.read")
  const b = await customerBundle(m[1])
  const d = clone(b.customer_details)
  d.cases = d.cases
    .filter((c: Any) => { const cd = S.cases.get(c.id); return cd ? canView(cd) : false })
    .map((c: Any) => { const x = S.cases.get(c.id)!.case; return { ...c, status: x.status, priority: x.priority, outcome: x.outcome } })
  d.quality_issues = d.quality_issues.map((qi: Any) => S.quality.find((x) => x.id === qi.id) ?? qi).filter((qi: Any) => qi.status !== "resolved")
  d.identity_candidates = d.identity_candidates.map((ic: Any) => S.identity.find((x) => x.id === ic.id) ?? ic)
  await audit("customer.view", "customer", m[1])
  return d
})
on("GET", "/customers/:id/profile-versions", async (m) => { need("customers.read"); return clone((await customerBundle(m[1])).profile_versions) })
on("GET", "/customers/:id/behavior", async (m) => {
  need("behavior.read")
  const b = clone((await customerBundle(m[1])).behavior)
  b.snapshots = b.snapshots.map((s: Any) => S.snapshots.find((x) => x.id === s.id) ?? s)
  return b
})
on("GET", "/customers/:id/graph", async (m) => { need("graph.read"); return clone((await customerBundle(m[1])).graph) })
on("GET", "/customers/:id/trade", async (m) => {
  need("trade.read")
  return clone((await customerBundle(m[1])).customer_trade).map((t: Any) => ({ ...t, reconciliation_status: S.trade.find((x) => x.id === t.id)?.reconciliation_status ?? t.reconciliation_status }))
})
on("GET", "/customers/:id/assets", async (m) => { need("assets.read"); return clone((await customerBundle(m[1])).customer_assets) })
on("GET", "/customers/:id/transactions", async (m, q) => {
  need("behavior.read")
  let rows: Any[] = (await customerBundle(m[1])).transactions
  const dir = q.get("direction")
  if (dir) rows = rows.filter((t) => t.direction === dir)
  return pageOf(rows, q, { booked: (t) => t.booked_at, amount: (t) => t.amount_base }, "-booked")
})
on("POST", "/customers/:id/reveal", () => { need("pii.reveal"); return unavailable() })
on("POST", "/customers/:id/analyze", () => { need("analysis.run"); return unavailable() })
on("POST", "/evidence/batch", (_m, _q, ids) => {
  need("customers.read")
  if ((ids ?? []).length > 200) err(422, "too_many_ids", "At most 200 evidence ids per request")
  return (ids ?? []).map((i: string) => core.evidence[i]).filter(Boolean)
})

// identity, context, baselines, trade, assets ----------------------
on("GET", "/identity-candidates", (_m, q) => {
  need("identity.review")
  let rows = S.identity
  const st = statusParam(q, "open")
  if (st) rows = rows.filter((r) => r.status === st)
  const k = q.get("match_kind")
  if (k) rows = rows.filter((r) => r.match_kind === k)
  return pageOf(rows, q, { score: (r) => r.score, created: (r) => r.created_at }, "-score")
})
on("POST", "/identity-candidates/:id/decide", async (m, _q, b) => {
  need("identity.review")
  const ic = S.identity.find((x) => x.id === m[1]) ?? notFound("identity candidate")
  if (ic.status !== "open") err(409, "already_decided", "This candidate was already decided")
  const screening = ic.match_kind === "screening"
  const ok = screening ? ["false_positive", "confirmed_match", "needs_verification"] : ["same_entity", "different_entities", "needs_verification"]
  if (!ok.includes(b?.decision)) err(422, "invalid_decision", `Use ${ok.join(", ")}`)
  const r = reasonOf(b?.reason)
  Object.assign(ic, { status: b.decision, decided_by: S.user.id, decided_at: iso(), reason: r })
  await audit("identity.decide", "identity_candidate", ic.id, { reason: r, changes: { decision: b.decision } })
  return { ok: true, job_id: null, note: DEMO_REANALYSIS.note }
})
on("POST", "/context-events/:id/verify", async (m, _q, b) => {
  need("context.verify")
  for (const p of Object.keys(shards)) {
    const s = await shards[p]
    for (const bundle of Object.values<Any>(s)) {
      const ce = bundle.customer_details.context_events.find((x: Any) => x.id === m[1])
      if (!ce) continue
      if (["verified", "rejected"].includes(ce.verification_status)) err(409, "already_decided", "Context event already decided")
      if (b?.decision === "verified" && !(b.evidence_id || ce.evidence_id)) err(422, "evidence_required", "Verifying context requires supporting evidence")
      const r = reasonOf(b?.reason)
      Object.assign(ce, { verification_status: b.decision, verified_by: S.user.id, verified_at: iso() })
      S.ctx[ce.id] = { verification_status: ce.verification_status, verified_by: ce.verified_by, verified_at: ce.verified_at }
      await audit("context.verify", "context_event", ce.id, { reason: r, changes: { decision: b.decision } })
      return { ok: true, job_id: null, note: DEMO_REANALYSIS.note }
    }
  }
  return notFound("context event")
})
on("GET", "/behavior-snapshots", (_m, q) => {
  need("behavior.read")
  let rows = S.snapshots
  const st = statusParam(q, "proposed")
  if (st) rows = rows.filter((r) => r.status === st)
  return pageOf(rows, q, { created: (r) => r.created_at }, "-created")
})
on("POST", "/behavior-snapshots/:id/decide", async (m, _q, b) => {
  need("behavior.approve_baseline")
  const s = S.snapshots.find((x) => x.id === m[1]) ?? notFound("baseline")
  if (s.status !== "proposed") err(409, "not_proposed", "Only proposed baselines can be decided")
  if (s.proposed_by && s.proposed_by === S.user.id) err(403, "self_approval", "The proposer cannot approve their own baseline change")
  const r = reasonOf(b?.reason)
  if (b?.decision === "approved") for (const x of S.snapshots) if (x.customer_id === s.customer_id && x.status === "active") x.status = "superseded"
  Object.assign(s, { status: b?.decision === "approved" ? "active" : "rejected", approved_by: S.user.id, approved_at: iso(), reason: r })
  await audit("baseline.decide", "behavior_snapshot", s.id, { reason: r, changes: { decision: b?.decision } })
  return { ok: true, job_id: null }
})
on("GET", "/trade-records", (_m, q) => {
  need("trade.read")
  let rows = S.trade
  const rec = q.get("reconciliation"), doc = q.get("document_status")
  if (rec) rows = rows.filter((r) => r.reconciliation_status === rec)
  if (doc) rows = rows.filter((r) => r.document_status === doc)
  return pageOf(rows, q, { invoice_date: (r) => r.invoice_date, amount: (r) => r.declared_amount_base }, "-invoice_date")
})
on("POST", "/trade-records/:id/review", async (m, _q, b) => {
  need("trade.review")
  const t = S.trade.find((x) => x.id === m[1]) ?? notFound("trade record")
  const r = reasonOf(b?.reason)
  const before = t.reconciliation_status
  t.reconciliation_status = b.reconciliation_status
  await audit("trade.review", "trade_record", t.id, { reason: r, changes: { from: before, to: b.reconciliation_status } })
  return { ok: true, job_id: null }
})
on("GET", "/digital-asset-events", (_m, q) => {
  need("assets.read")
  let rows: Any[] = core.asset_events
  const p = q.get("provenance_status")
  if (p) rows = rows.filter((r) => r.provenance_status === p)
  return pageOf(rows, q, { occurred: (r) => r.occurred_at, amount: (r) => r.amount_base }, "-occurred")
})

// alerts -----------------------------------------------------------
on("GET", "/alerts", (_m, q) => {
  need("alerts.read")
  let rows = S.alerts
  const st = statusParam(q, "open")
  if (st) rows = rows.filter((a) => a.status === st)
  for (const p of ["priority", "category", "source"]) { const v = q.get(p); if (v) rows = rows.filter((a) => a[p] === v) }
  if (q.get("unassigned") === "true") rows = rows.filter((a) => !a.case_id)
  return pageOf(rows, q, { created: (a) => a.created_at, priority: (a) => prioRank(a.priority), occurrences: (a) => a.occurrences }, "priority")
})
on("POST", "/alerts/group", async (_m, _q, b) => {
  need("alerts.manage")
  const r = reasonOf(b?.reason)
  const alerts = (b?.alert_ids ?? []).map((id: string) => S.alerts.find((a) => a.id === id))
  if (!alerts.length || alerts.some((a: Any) => !a)) notFound("alert")
  const custs = new Set(alerts.map((a: Any) => a.customer_id))
  if (custs.size !== 1) err(422, "mixed_customers", "Alerts must belong to one customer")
  const cid = [...custs][0] as string
  let d: Any
  if (b.case_id) {
    d = caseFor(b.case_id)
    if (d.case.customer_id !== cid) err(422, "case_customer_mismatch", "Case belongs to another customer")
    if (d.case.status === "closed") err(409, "case_closed", "Reopen the case first")
  } else {
    const bundle = await customerBundle(cid)
    const prio = alerts.map((a: Any) => a.priority).sort((x: string, y: string) => prioRank(x) - prioRank(y))[0]
    const id = uid()
    const evIds = new Set<string>()
    for (const a of bundle.customer_details.agent_results) for (const e of [...(a.evidence_ids ?? []), ...(a.counterevidence_ids ?? [])]) evIds.add(e)
    d = {
      case: { id, reference: nextRef("CASE", [...S.cases.values()].map((x) => x.case.reference)), customer_id: cid, status: "new",
        priority: prio === "monitor" ? "routine_review" : prio, categories: [...new Set(alerts.map((a: Any) => a.category))].sort(),
        opened_at: iso(), sla_due_at: new Date(now().getTime() + 2 * DAY).toISOString(), status_changed_at: iso(), closed_at: null,
        outcome: null, proposed_outcome: null, proposed_by: null, owner_id: null, decision_reason: null, committee_required: false,
        human_seconds: 0, external_wait_seconds: 0, machine_seconds: 0, lock_version: 1 },
      customer: clone(bundle.customer_details.customer), assessment: clone(bundle.customer_details.assessment),
      agent_results: clone(bundle.customer_details.agent_results), evidence: [...evIds].map((e) => core.evidence[e]).filter(Boolean),
      events: [{ id: uid(), case_id: id, event_type: "created", from_status: null, to_status: "new", actor_id: S.user.id, actor_name: userName(S.user.id), reason: r, data: { alerts: alerts.map((a: Any) => a.id) }, created_at: iso() }],
      notes: [], tasks: [], assignments: [], committee_decisions: [],
    }
    S.cases.set(id, d)
  }
  for (const a of alerts) {
    if (a.case_id && a.case_id !== d.case.id) err(409, "alert_in_other_case", "An alert already belongs to another case", { alert_id: a.id })
    a.case_id = d.case.id
    a.status = "in_case"
  }
  await audit("alerts.group", "case", d.case.id, { reason: r, changes: { alerts: alerts.map((a: Any) => a.id) } })
  return { case_id: d.case.id, reference: d.case.reference }
})
on("POST", "/alerts/:id/dismiss", async (m, _q, b) => {
  need("alerts.manage")
  const a = S.alerts.find((x) => x.id === m[1]) ?? notFound("alert")
  if (a.mandatory) err(409, "mandatory_alert", "Mandatory upstream alerts cannot be dismissed; route them to a case")
  if (a.status !== "open") err(409, "invalid_state", `Alert is ${a.status}`)
  const r = reasonOf(b?.reason)
  a.status = "dismissed"
  await audit("alert.dismiss", "alert", a.id, { reason: r })
  return { ok: true }
})

// cases --------------------------------------------------------------
on("GET", "/cases", (_m, q) => {
  needAny("cases.read_all", "cases.read_assigned")
  let ds = [...S.cases.values()]
  if (!can("cases.read_all") || q.get("mine") === "true") ds = ds.filter((d) => d.case.owner_id === S.user.id || isAssigned(d, S.user.id))
  const st = q.get("status")
  if (st) ds = ds.filter((d) => d.case.status === st)
  else if (q.get("open_only") !== "false") ds = ds.filter((d) => d.case.status !== "closed")
  const pr = q.get("priority")
  if (pr) ds = ds.filter((d) => d.case.priority === pr)
  if (q.get("overdue") === "true") ds = ds.filter((d) => overdue(d.case))
  const term = (q.get("q") ?? "").trim()
  if (term) ds = ds.filter((d) => d.case.reference === term.toUpperCase() || (S.customers.get(d.case.customer_id)?.display_name ?? "").toLowerCase().includes(term.toLowerCase()))
  return pageOf(ds.map(caseRow), q, { opened: (c) => c.opened_at, sla: (c) => c.sla_due_at, priority: (c) => prioRank(c.priority), reference: (c) => c.reference }, "sla")
})
on("GET", "/cases/:id", async (m) => {
  needAny("cases.read_all", "cases.read_assigned")
  const d = caseFor(m[1])
  await audit("case.view", "case", m[1])
  return caseDetailView(d)
})
on("POST", "/cases/:id/transitions", (m, _q, b) => transition(m[1], b))
on("POST", "/cases/:id/notes", async (m, _q, b) => {
  needAny("cases.work", "cases.approve", "committee.decide")
  const d = caseFor(m[1])
  if (d.case.status === "closed") err(409, "case_closed", "Closed cases are read-only")
  const body = String(b?.body ?? "").trim()
  if (!body) err(422, "validation_error", "Note is empty")
  const n = { id: uid(), case_id: d.case.id, author_id: S.user.id, author_name: userName(S.user.id), body, confidential: !!b.confidential, created_at: iso() }
  d.notes.push(n)
  await audit("case.note", "case", d.case.id, { changes: { note_id: n.id, length: body.length } })
  return n
})
on("POST", "/cases/:id/tasks", async (m, _q, b) => {
  needAny("cases.work", "cases.assign")
  const d = caseFor(m[1])
  if (d.case.status === "closed") err(409, "case_closed", "Closed cases are read-only")
  const title = String(b?.title ?? "").trim()
  if (title.length < 3) err(422, "validation_error", "Title too short")
  const assignee = b.assignee_id ?? S.user.id
  const t = { id: uid(), case_id: d.case.id, title, assignee_id: assignee, assignee_name: userName(assignee), due_at: b.due_at ?? null, status: "open", created_by: S.user.id, created_at: iso() }
  d.tasks.push(t)
  await audit("case.task_created", "case", d.case.id, { changes: { task_id: t.id } })
  return t
})
on("PATCH", "/cases/:id/tasks/:tid", async (m, _q, b) => {
  needAny("cases.work", "cases.assign")
  const d = caseFor(m[1])
  const t = d.tasks.find((x: Any) => x.id === m[2]) ?? notFound("task")
  t.status = b.status
  t.completed_at = b.status === "done" ? iso() : null
  await audit("case.task_updated", "case", d.case.id, { changes: { task_id: t.id, status: b.status } })
  return t
})
on("POST", "/cases/:id/committee-decisions", async (m, _q, b) => {
  need("committee.decide")
  const d = caseFor(m[1])
  if (d.case.status !== "committee_review") err(409, "invalid_state", "Case is not awaiting a committee decision")
  if (!isAssigned(d, S.user.id, ["committee"])) err(403, "not_committee_member", "You are not assigned to this committee review")
  if (!OUTCOMES.includes(b?.decision)) err(422, "invalid_outcome", "Unknown decision", { allowed: OUTCOMES })
  const r = reasonOf(b?.reason)
  if (d.committee_decisions.some((x: Any) => x.member_id === S.user.id)) err(409, "already_decided", "You already recorded a decision for this case")
  const v = { id: uid(), case_id: d.case.id, member_id: S.user.id, member_name: userName(S.user.id), round: 1, decision: b.decision, reason: r, created_at: iso() }
  d.committee_decisions.push(v)
  d.events.push({ id: uid(), case_id: d.case.id, event_type: "committee_decision", actor_id: S.user.id, actor_name: userName(S.user.id), reason: r, data: { decision: b.decision }, created_at: iso() })
  await audit("committee.decide", "case", d.case.id, { reason: r, changes: { decision: b.decision } })
  return v
})
on("GET", "/committee/queue", () => {
  need("committee.decide")
  return [...S.cases.values()]
    .filter((d) => d.case.status === "committee_review" && isAssigned(d, S.user.id, ["committee"]))
    .sort((a, b) => String(a.case.sla_due_at).localeCompare(String(b.case.sla_due_at)))
    .map((d) => ({ ...caseRow(d), my_decision: d.committee_decisions.find((x: Any) => x.member_id === S.user.id)?.decision ?? null, votes: d.committee_decisions.length }))
})
on("GET", "/assignable-users", (_m, q) => {
  needAny("cases.assign", "cases.approve", "verification.request")
  const role = q.get("role") ?? "analyst"
  const load: Record<string, number> = {}
  for (const d of S.cases.values()) if (d.case.status !== "closed" && d.case.owner_id) load[d.case.owner_id] = (load[d.case.owner_id] ?? 0) + 1
  return clone(core.assignable[role] ?? []).map((u: Any) => ({ ...u, open_cases: load[u.id] ?? 0 }))
})

// verification -------------------------------------------------------
on("GET", "/verification/options", () => { needAny("verification.request", "verification.respond"); return clone(core.verification_options) })
on("POST", "/verification-requests", async (_m, _q, b) => {
  need("verification.request")
  const cust = S.customers.get(b?.customer_id) ?? notFound("customer")
  const fields: string[] = b.fields ?? [], docs: string[] = b.documents ?? []
  if (!fields.length && !docs.length && !(b.context_event_ids ?? []).length) err(422, "nothing_requested", "Request at least one field, document or context verification")
  let d: Any = null
  if (b.case_id) {
    d = caseFor(b.case_id)
    if (d.case.customer_id !== cust.id) err(422, "case_customer_mismatch", "Case belongs to another customer")
    if (d.case.owner_id !== S.user.id && !can("cases.assign")) err(403, "not_case_owner", "Only the case owner can request verification")
  }
  const officers = usersWithRole("branch_officer")
  const recipient = b.recipient_id ? officers.find((u) => u.id === b.recipient_id) : officers.find((u) => u.branch_code === cust.branch_code)
  if (!recipient) err(409, "no_branch_officer", "No active branch officer is available for this customer's branch — choose a branch officer")
  const id = uid()
  const request = {
    id, reference: nextRef("VR", [...S.vrs.values()].map((v) => v.request.reference)), customer_id: cust.id, case_id: d?.case.id ?? null,
    quality_issue_ids: b.quality_issue_ids ?? [], requested_fields: fields,
    requested_documents: [...docs, ...(b.context_event_ids ?? []).map((c: string) => `context_event:${c}`)],
    instructions: (b.instructions ?? "").trim() || null, reason_code: b.reason_code, recipient_id: recipient.id,
    branch_code: cust.branch_code, due_at: new Date(now().getTime() + (b.due_days ?? 5) * DAY).toISOString(),
    status: "open", requested_by: S.user.id, created_at: iso(), resolved_at: null,
  }
  S.vrs.set(id, { request, responses: [], customer: { id: cust.id, external_id: cust.external_id, display_name: cust.display_name, display_name_ar: cust.display_name_ar, branch_code: cust.branch_code } })
  if (d) systemMove(d, "await_verification", { verification_request: request.reference })
  notify([recipient.id], "verification_request", "notif.verification_request", { reference: request.reference }, "/branch")
  await audit("verification.request", "verification_request", id, { changes: { customer_id: cust.id, fields, documents: docs, case_id: b.case_id ?? null } })
  return clone(request)
})
on("GET", "/verification-requests", (_m, q) => {
  need("verification.review")
  let rows = [...S.vrs.values()].map((v) => v.request)
  if (!can("cases.read_all")) rows = rows.filter((r) => r.requested_by === S.user.id)
  const st = q.get("status")
  if (st) rows = rows.filter((r) => r.status === st)
  const view = rows.map((r) => {
    const c = S.customers.get(r.customer_id)
    return { ...r, customer_name: c?.display_name, customer_name_ar: c?.display_name_ar, recipient_name: userName(r.recipient_id), overdue: r.status === "open" && new Date(r.due_at) < now() }
  })
  return pageOf(view, q, { due: (r) => r.due_at, created: (r) => r.created_at }, "due")
})
on("GET", "/verification-requests/:id", (m) => {
  need("verification.review")
  const v = S.vrs.get(m[1]) ?? notFound("verification request")
  if (v.request.case_id) caseFor(v.request.case_id)
  return clone({ request: v.request, responses: v.responses, customer: v.customer })
})
on("POST", "/verification-responses/:id/review", async (m, _q, b) => {
  need("verification.review")
  const v = [...S.vrs.values()].find((x) => x.responses.some((r: Any) => r.id === m[1])) ?? notFound("verification response")
  const resp = v.responses.find((r: Any) => r.id === m[1])
  if (v.request.case_id) caseFor(v.request.case_id)
  if (resp.review_status !== "pending") err(409, "already_reviewed", "This response was already reviewed")
  if (resp.responder_id === S.user.id) err(403, "self_approval", "You cannot verify your own submission")
  const r = reasonOf(b?.reason)
  Object.assign(resp, { reviewer_id: S.user.id, reviewed_at: iso(), review_reason: r })
  if (b.decision === "reject") {
    resp.review_status = "rejected"
    v.request.status = "open"
    notify([v.request.recipient_id], "verification_rejected", "notif.verification_rejected", { reference: v.request.reference }, "/branch")
    await audit("verification.reject", "verification_request", v.request.id, { reason: r })
    return { decision: "reject" }
  }
  if (b.decision !== "accept") err(422, "invalid_decision", "Decision must be accept or reject")
  resp.review_status = "accepted"
  v.request.status = "accepted"
  v.request.resolved_at = iso()
  for (const q of S.quality) if (v.request.quality_issue_ids.includes(q.id) && !["resolved", "waived"].includes(q.status))
    Object.assign(q, { status: "resolved", resolution: `Resolved by verified response ${v.request.reference}`, resolved_by: S.user.id, resolved_at: iso() })
  const d = v.request.case_id ? S.cases.get(v.request.case_id) : null
  if (d && systemMove(d, "verification_resolved", { verification_request: v.request.reference })) systemMove(d, "reanalysis_complete", DEMO_REANALYSIS)
  await audit("verification.accept", "verification_request", v.request.id, { reason: r, changes: { decision: "accept" } })
  return { decision: "accept", note: DEMO_REANALYSIS.note }
})
on("GET", "/branch/inbox", (_m, q) => {
  need("verification.respond")
  const st = q.get("status") ?? "open"
  return [...S.vrs.values()]
    .filter((v) => v.request.recipient_id === S.user.id && (st === "all" || v.request.status === st))
    .sort((a, b) => String(a.request.due_at).localeCompare(String(b.request.due_at)))
    .map(branchView)
})
on("POST", "/branch/requests/:id/respond", async (m, _q, b) => {
  need("verification.respond")
  const v = S.vrs.get(m[1])
  if (!v || v.request.recipient_id !== S.user.id) notFound("verification request")
  if (v.request.status !== "open") err(409, "invalid_state", `Request is ${v.request.status}`)
  const extra = [...Object.keys(b?.field_values ?? {}), ...Object.keys(b?.unavailable ?? {})].filter((f) => !v.request.requested_fields.includes(f))
  if (extra.length) err(422, "fields_not_requested", "Only requested fields can be provided", { fields: extra })
  for (const [f, why] of Object.entries(b?.unavailable ?? {})) if (!String(why).trim()) err(422, "explanation_required", `Explain why ${f} is unavailable`)
  if ((b?.document_ids ?? []).length) unavailable()
  const resp = { id: uid(), request_id: v.request.id, responder_id: S.user.id, field_values: b.field_values ?? {}, unavailable_fields: b.unavailable ?? {},
    explanation: (b.explanation ?? "").trim() || null, document_ids: [], documents: [], review_status: "pending", review_reason: null, created_at: iso() }
  v.responses.push(resp)
  v.request.status = "submitted"
  notify([v.request.requested_by], "verification_submitted", "notif.verification_submitted", { reference: v.request.reference }, `/verifications/${v.request.id}`)
  await audit("verification.respond", "verification_request", v.request.id, { changes: { fields: Object.keys(resp.field_values) } })
  return { id: resp.id, status: "submitted" }
})
on("POST", "/documents", () => { need("documents.upload"); return unavailable() })

// reports --------------------------------------------------------------
on("GET", "/reports", (_m, q) => {
  needAny("reports.draft", "reports.approve")
  let rows = [...S.reports.values()].filter((r) => can("cases.read_all") || S.cases.get(r.report.case_id)?.case.owner_id === S.user.id)
  const st = q.get("status")
  if (st) rows = rows.filter((r) => r.report.status === st)
  return pageOf(rows.map(reportRow), q, { created: (r) => r.created_at, updated: (r) => r.updated_at }, "-updated")
})
on("POST", "/reports", async (_m, _q, b) => {
  need("reports.draft")
  const d = caseFor(b?.case_id)
  if (d.case.owner_id !== S.user.id && !can("cases.assign")) err(403, "not_case_owner", "Only the case owner can draft a report")
  const [content, refs] = buildReportContent(d)
  const id = uid()
  const report = { id, case_id: d.case.id, reference: nextRef("RPT", [...S.reports.values()].map((r) => r.report.reference)), kind: b.kind,
    status: "draft", current_version: 1, author_id: S.user.id, approver_id: null, approved_at: null, submitted_externally: false, created_at: iso(), updated_at: iso() }
  const version = { id: uid(), report_id: id, version: 1, content, evidence_refs: refs, author_id: S.user.id, generated_by: "template", change_note: "Generated from stored case evidence", created_at: iso() }
  S.reports.set(id, { report, version, versions: [version], fullVersions: [version] })
  await audit("report.create", "report", id, { changes: { case: d.case.reference, kind: b.kind, evidence_refs: refs.length } })
  return clone(report)
})
on("GET", "/reports/:id", (m, q) => {
  needAny("reports.draft", "reports.approve")
  const r = reportFor(m[1])
  const want = Number(q.get("version") ?? r.report.current_version)
  const v = r.fullVersions.find((x: Any) => x.version === want) ?? r.version
  return clone({ report: r.report, version: v, versions: r.versions })
})
on("PUT", "/reports/:id/narrative", async (m, _q, b) => {
  need("reports.draft")
  const r = reportFor(m[1])
  if (!["draft", "rejected"].includes(r.report.status)) err(409, "invalid_state", "Only drafts can be edited")
  if (b?.expected_version !== r.report.current_version) err(409, "version_conflict", "The report changed; reload and retry", { current_version: r.report.current_version })
  const v = { ...clone(r.version), id: uid(), version: r.report.current_version + 1, author_id: S.user.id, generated_by: "analyst", change_note: (b.note ?? "").slice(0, 500) || null, created_at: iso() }
  v.content.analyst_narrative = String(b.narrative ?? "")
  r.fullVersions.push(v)
  r.versions.push({ id: v.id, version: v.version, author_id: v.author_id, generated_by: v.generated_by, change_note: v.change_note, created_at: v.created_at })
  r.version = v
  r.report.current_version = v.version
  r.report.status = "draft"
  r.report.updated_at = iso()
  await audit("report.edit", "report", r.report.id, { changes: { version: v.version } })
  return { version: v.version }
})
on("POST", "/reports/:id/submit", async (m) => {
  need("reports.draft")
  const r = reportFor(m[1])
  if (!["draft", "rejected"].includes(r.report.status)) err(409, "invalid_state", "Report is not a draft")
  r.report.status = "pending_approval"
  r.report.updated_at = iso()
  await audit("report.submit", "report", r.report.id, { changes: { version: r.report.current_version } })
  return { status: r.report.status }
})
on("POST", "/reports/:id/decision", async (m, _q, b) => {
  need("reports.approve")
  const r = reportFor(m[1])
  if (r.report.status !== "pending_approval") err(409, "invalid_state", "Report is not awaiting approval")
  const authors = new Set([r.report.author_id, ...r.fullVersions.map((v: Any) => v.author_id)])
  if (authors.has(S.user.id)) {
    await audit("report.approve", "report", r.report.id, { outcome: "denied", reason: "self-approval" })
    err(403, "self_approval", "Authors cannot approve their own report")
  }
  const reason = reasonOf(b?.reason)
  r.report.status = b.decision
  if (b.decision === "approved") Object.assign(r.report, { approver_id: S.user.id, approved_at: iso() })
  r.report.updated_at = iso()
  await audit(`report.${b.decision}`, "report", r.report.id, { reason, changes: { version: r.report.current_version } })
  return { status: r.report.status }
})
on("POST", "/reports/:id/export", async (m, _q, b) => {
  need("reports.export")
  const r = reportFor(m[1])
  if (r.report.status !== "approved") err(409, "not_approved", "Only approved reports can be exported")
  const reason = reasonOf(b?.reason)
  const out = exportReport(r, b.format)
  await audit("report.export", "report", r.report.id, { reason, changes: { format: b.format, checksum: await sha256(out.data) } })
  return new Response(out.data, { headers: { "Content-Type": out.type, "Content-Disposition": `attachment; filename*=UTF-8''${encodeURIComponent(out.name)}` } })
})

// data ---------------------------------------------------------------
on("GET", "/sources", () => { needAny("ingestion.manage", "quality.read"); return clone(core.sources) })
on("GET", "/ingestion/schemas", () => { need("ingestion.manage"); return clone(core.ingestion_schemas) })
on("GET", "/ingestion/batches", (_m, q) => { need("ingestion.manage"); return pageOf(core.ingestion_batches, q, { received: (r) => r.received_at }, "-received") })
on("GET", "/ingestion/batches/:id", (m) => {
  need("ingestion.manage")
  const b = core.ingestion_batches.find((x: Any) => x.id === m[1]) ?? notFound("batch")
  return { batch: clone(b), errors: [] }
})
on("POST", "/ingestion/batches", () => { need("ingestion.manage"); return unavailable() })
on("POST", "/ingestion/batches/:id/commit", () => { need("ingestion.manage"); return unavailable() })
on("GET", "/quality/issues", (_m, q) => {
  need("quality.read")
  let rows = S.quality
  const st = statusParam(q, "open")
  if (st === "open") rows = rows.filter((r) => !["resolved", "waived"].includes(r.status))
  else if (st) rows = rows.filter((r) => r.status === st)
  for (const p of ["issue_type", "severity"]) { const v = q.get(p); if (v) rows = rows.filter((r) => r[p] === v) }
  return pageOf(rows, q, { created: (r) => r.created_at, due: (r) => r.due_at }, "-created")
})
on("GET", "/quality/summary", () => { need("quality.read"); return clone(core.quality_summary) })
on("POST", "/quality/issues/:id/actions", async (m, _q, b) => {
  need("quality.manage")
  const qi = S.quality.find((x) => x.id === m[1]) ?? notFound("issue")
  if (["resolved", "waived"].includes(qi.status)) err(409, "invalid_state", "Issue is closed")
  const r = reasonOf(b?.reason)
  if (b.action === "assign") Object.assign(qi, { owner_id: b.owner_id ?? S.user.id, status: "assigned", due_at: qi.due_at ?? new Date(now().getTime() + 7 * DAY).toISOString() })
  else if (b.action === "waive") {
    if (qi.severity === "high" && !can("cases.approve")) err(403, "approval_required", "High-severity issues can only be waived by a compliance manager")
    Object.assign(qi, { status: "waived", resolution: r, resolved_by: S.user.id, resolved_at: iso() })
  } else {
    if (qi.record_type === "customer_profile" && ["missing", "stale", "expired", "contradictory"].includes(qi.issue_type))
      err(409, "verification_required", "Resolve this issue through a branch verification request")
    Object.assign(qi, { status: "resolved", resolution: r, resolved_by: S.user.id, resolved_at: iso() })
  }
  await audit(`quality.${b.action}`, "data_quality_issue", qi.id, { reason: r })
  return clone(qi)
})

// governance -----------------------------------------------------------
on("GET", "/policies", () => { need("policies.read"); return { ...clone(core.policies), items: clone(S.policies).sort((a: Any, b: Any) => b.version - a.version) } })
on("GET", "/policies/:id", (m) => {
  need("policies.read")
  const p = S.policies.find((x) => x.id === m[1]) ?? notFound("policy")
  const active = S.policies.find((x) => x.status === "active")
  return { policy: clone(p), diff_vs_active: S.policyDetails[p.id]?.diff_vs_active ?? diff(active?.config ?? {}, p.config), active_version: active?.version ?? null }
})
function diff(a: Any, b: Any, prefix = ""): Record<string, Any> {
  const out: Record<string, Any> = {}
  for (const k of [...new Set([...Object.keys(a ?? {}), ...Object.keys(b ?? {})])].sort()) {
    const x = a?.[k], y = b?.[k]
    if (x && y && typeof x === "object" && typeof y === "object" && !Array.isArray(x)) Object.assign(out, diff(x, y, `${prefix}${k}.`))
    else if (JSON.stringify(x) !== JSON.stringify(y)) out[`${prefix}${k}`] = { from: x, to: y }
  }
  return out
}
function merge(base: Any, over: Any): Any {
  const out = clone(base)
  for (const [k, v] of Object.entries<Any>(over ?? {})) out[k] = v && typeof v === "object" && !Array.isArray(v) && typeof out[k] === "object" ? merge(out[k], v) : v
  return out
}
on("POST", "/policies", async (_m, _q, b) => {
  need("policies.propose")
  const active = S.policies.find((x) => x.status === "active")
  const cfg = merge(core.policies.defaults, merge(active?.config ?? {}, b?.config ?? {}))
  const f = cfg.fusion ?? {}
  if (!(f.verification_threshold < f.review_threshold && f.review_threshold < f.urgent_threshold)) err(422, "invalid_thresholds", "Thresholds must satisfy verification < review < urgent")
  const reason = reasonOf(b?.change_reason, 10)
  const p = { id: uid(), name: "fusion", version: Math.max(...S.policies.map((x) => x.version)) + 1, status: "draft", config: cfg, change_reason: reason,
    proposed_by: S.user.id, approved_by: null, approved_at: null, activated_at: null, effective_from: null, based_on_version: active?.version ?? null, created_at: iso(),
    replay_result: { unavailable: true, note: "Replay re-runs the engine on stored data and needs the RASD server; it is not run in the browser demo." } }
  S.policies.push(p)
  await audit("policy.propose", "policy", p.id, { reason, changes: { version: p.version, diff: diff(active?.config ?? {}, cfg) } })
  return { ...clone(p), replay_job_id: null }
})
on("POST", "/policies/:id/actions", async (m, _q, b) => {
  needAny("policies.propose", "policies.approve")
  const p = S.policies.find((x) => x.id === m[1]) ?? notFound("policy")
  const r = reasonOf(b?.reason)
  const a = b.action
  if (a === "submit") {
    if (!can("policies.propose") || p.status !== "draft") err(409, "invalid_state", "Only drafts can be submitted")
    p.status = "pending_approval"
  } else if (a === "approve" || a === "reject") {
    if (!can("policies.approve")) err(403, "permission_denied", "You are not allowed to perform this action")
    if (p.status !== "pending_approval") err(409, "invalid_state", "Policy is not awaiting approval")
    if (p.proposed_by === S.user.id) {
      await audit(`policy.${a}`, "policy", p.id, { outcome: "denied", reason: "self-approval" })
      err(403, "self_approval", "The proposer cannot approve their own policy change")
    }
    Object.assign(p, { status: a === "approve" ? "approved" : "rejected", approved_by: S.user.id, approved_at: iso() })
  } else if (a === "activate" || a === "rollback") {
    if (!can("policies.approve")) err(403, "permission_denied", "You are not allowed to perform this action")
    if (a === "activate" && p.status !== "approved") err(409, "invalid_state", "Only approved policies can be activated")
    if (a === "rollback" && p.status !== "retired") err(409, "invalid_state", "Rollback re-activates a retired version")
    for (const x of S.policies) if (x.status === "active") x.status = "retired"
    Object.assign(p, { status: "active", activated_at: iso(), effective_from: iso() })
  }
  await audit(`policy.${a}`, "policy", p.id, { reason: r, changes: { version: p.version, status: p.status } })
  return clone(p)
})
on("GET", "/audit", (_m, q) => {
  need("audit.read")
  let rows = S.audit
  const action = q.get("action"), actor = q.get("actor"), rt = q.get("resource_type"), rid = q.get("resource_id"), outcome = q.get("outcome")
  if (action) rows = rows.filter((e) => e.action.startsWith(action))
  if (actor) rows = rows.filter((e) => e.actor_name === actor.toLowerCase())
  if (rt) rows = rows.filter((e) => e.resource_type === rt)
  if (rid) rows = rows.filter((e) => e.resource_id === rid)
  if (outcome) rows = rows.filter((e) => e.outcome === outcome)
  return pageOf(rows, q, { id: (e) => e.id, occurred: (e) => e.occurred_at }, "-id")
})
on("POST", "/audit/verify-chain", async () => {
  need("audit.read")
  // Each entry must name its predecessor's hash. Entries written in this browser are also re-hashed.
  // (The server re-computes its own hashes in the database; the browser cannot repeat that for
  // recorded entries, so for those it checks the linkage.)
  let prev: string | null = null
  let checked = 0
  for (const e of S.audit) {
    checked++
    if (checked > 1 && e.prev_hash !== prev) return { checked, intact: false, first_broken_id: e.id }
    if (e.browser && e.hash !== (await sha256((e.prev_hash ?? "") + auditBody(e)))) return { checked, intact: false, first_broken_id: e.id }
    prev = e.hash
  }
  await audit("audit.verify_chain", "audit_log", null, { changes: { checked, intact: true } })
  return { checked, intact: true, first_broken_id: null }
})
on("GET", "/users", () => { need("users.manage"); return clone(S.users) })
on("GET", "/roles", () => { need("users.manage"); return clone(core.roles) })
function rolePerms(roles: string[]): string[] {
  const set = new Set<string>()
  for (const r of core.roles) if (roles.includes(r.role)) for (const p of r.permissions) set.add(p)
  return [...set].sort()
}
function checkRoles(roles: string[], target: string | null): string[] {
  for (const r of roles) {
    const def = core.roles.find((x: Any) => x.role === r)
    if (!def) err(422, "invalid_role", `Unknown role ${r}`)
    if (!def.allowed) err(422, "role_not_allowed", `Role ${r} is not allowed in this tenant`)
  }
  if (target === S.user.id) err(403, "self_grant", "You cannot change your own roles")
  return roles
}
on("POST", "/users", async (_m, _q, b) => {
  need("users.manage")
  const roles = checkRoles(b?.roles ?? [], null)
  const username = String(b?.username ?? "").toLowerCase()
  if (!/^[a-z0-9][a-z0-9._-]{2,79}$/.test(username)) err(422, "validation_error", "Invalid username")
  if (S.users.some((u) => u.username === username) || meFor(username)) err(409, "username_taken", "Username already exists")
  if (roles.includes("branch_officer") && !b.branch_code) err(422, "branch_required", "Branch officers need a branch code")
  const reason = reasonOf(b?.reason)
  const row = { id: uid(), username, display_name: b.display_name, display_name_ar: b.display_name_ar ?? null, email: b.email ?? null, roles,
    active: true, locked: false, mfa_enabled: false, branch_code: b.branch_code ?? null, last_login_at: null, must_change_password: false, locale: b.locale ?? "ar" }
  S.users.push(row)
  S.extraMe[username] = { ...clone(S.user), id: row.id, username, display_name: row.display_name, display_name_ar: row.display_name_ar, roles,
    permissions: rolePerms(roles), branch_code: row.branch_code, locale: row.locale, mfa_enabled: false, mfa_passed: true, mfa_setup_required: false, must_change_password: false }
  await audit("users.create", "user", row.id, { reason, changes: { username, roles } })
  return { ...clone(row), temporary_password: "demo" }
})
on("PATCH", "/users/:id", async (m, _q, b) => {
  need("users.manage")
  const u = S.users.find((x) => x.id === m[1]) ?? notFound("user")
  const reason = reasonOf(b?.reason)
  const changes: Any = {}
  if (b.roles) { const before = u.roles; u.roles = checkRoles(b.roles, u.id); changes.roles = { from: before, to: u.roles } }
  if (b.active != null) { if (u.id === S.user.id) err(403, "self_deactivate", "You cannot deactivate yourself"); u.active = b.active; changes.active = b.active }
  if (b.branch_code != null) { u.branch_code = b.branch_code || null; changes.branch_code = u.branch_code }
  if (b.unlock) { u.locked = false; changes.unlocked = true }
  const out: Any = clone(u)
  if (b.reset_password) { if (u.id === S.user.id) err(403, "self_reset", "Use the password change screen for your own account"); out.temporary_password = "demo"; changes.password_reset = true }
  const me2 = meFor(u.username)
  if (me2) { me2.roles = u.roles; me2.permissions = rolePerms(u.roles) }
  await audit("users.update", "user", u.id, { reason, changes })
  return out
})
on("GET", "/system/health", () => { need("system.health"); return clone(core.system_health) })
on("GET", "/jobs", (_m, q) => {
  needAny("system.health", "analysis.run", "ingestion.manage", "simulation.run")
  let rows: Any[] = core.jobs
  const st = q.get("status")
  if (st) rows = rows.filter((j) => j.status === st)
  return pageOf(rows, q, { created: (j) => j.created_at }, "-created")
})
on("POST", "/jobs/:id/retry", () => { need("jobs.retry"); return unavailable() })
on("GET", "/simulation/runs", () => { need("simulation.read"); return clone(core.simulation.runs) })
on("GET", "/simulation/runs/:id", (m) => { need("simulation.read"); return clone(core.simulation.details[m[1]] ?? notFound("simulation run")) })
on("POST", "/simulation/runs", () => { need("simulation.run"); return unavailable() })

// ------------------------------------------------------------------ entry point

export async function demoFetch(path: string, opts: { method?: string; body?: unknown; form?: FormData; raw?: boolean } = {}): Promise<Any> {
  await loadCore()
  const method = opts.method ?? (opts.body !== undefined || opts.form ? "POST" : "GET")
  const url = new URL(path, "https://demo.local")
  for (const [m, re, h] of routes) {
    if (m !== method) continue
    const match = url.pathname.match(re)
    if (!match) continue
    if (opts.form) return unavailable()
    let result: Any
    try {
      result = await h(match, url.searchParams, opts.body === undefined ? undefined : clone(opts.body))
    } finally {
      if (dirty) { save(); dirty = false } // denied attempts are audited too, so save on errors as well
    }
    if (opts.raw && !(result instanceof Response)) return new Response(JSON.stringify(result), { headers: { "Content-Type": "application/json" } })
    return result
  }
  return err(404, "not_found", `${method} ${url.pathname} is not part of the browser demo`)
}
