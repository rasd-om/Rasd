import { useMemo, useState } from "react"
import { useI18n } from "../i18n"
import { Icon } from "./Icon"
import { StatusChip } from "./ui"

export type GNode = { id: string; kind: string; label: string; label_ar?: string | null; customer_id?: string; verification_status?: string; cp_type?: string }
export type GEdge = {
  source: string; target: string; kind: string; ownership_pct?: number | null; verification_status?: string
  evidence_id?: string | null; confidence?: string | null; count?: number; total_base?: number; score?: number; status?: string
}

const KIND_COLOR: Record<string, string> = {
  customer: "var(--accent)", individual: "var(--info)", person: "var(--info)", business: "var(--warning)", counterparty: "var(--muted)",
}

/** Deterministic radial layout: the subject at the centre, neighbours grouped by relation type and
 *  spread over the full circle. Deterministic so the same customer always renders the same way for
 *  two analysts comparing notes. */
function layout(nodes: GNode[], edges: GEdge[], w: number, h: number) {
  const center = nodes[0]?.id
  const order = ["owns", "identity", "trade", "payment"] as const
  const rings: Record<string, string[]> = { owns: [], identity: [], trade: [], payment: [] }
  const seen = new Set([center])
  for (const e of edges) {
    const bucket = e.kind.startsWith("identity") ? "identity" : ["owns", "controls", "director_of"].includes(e.kind) ? "owns" : e.kind === "trade" ? "trade" : "payment"
    for (const n of [e.source, e.target]) {
      if (seen.has(n)) continue
      seen.add(n)
      rings[bucket].push(n)
    }
  }
  const pos: Record<string, { x: number; y: number }> = { [center]: { x: w / 2, y: h / 2 } }
  const total = order.reduce((a, k) => a + rings[k].length, 0)
  if (!total) return pos
  // Each group gets a slice of the circle proportional to its size; nodes sit evenly inside it.
  const rx = w * 0.36
  const ry = h * 0.34
  let angle = -Math.PI / 2
  for (const k of order) {
    const list = rings[k]
    if (!list.length) continue
    const slice = (2 * Math.PI * list.length) / total
    // Two rings when a group is large, so labels do not collide.
    list.forEach((id, i) => {
      const a = angle + (slice * (i + 0.5)) / list.length
      const ring = list.length > 10 && i % 2 === 1 ? 0.72 : 1
      pos[id] = { x: w / 2 + rx * ring * Math.cos(a), y: h / 2 + ry * ring * Math.sin(a) }
    })
    angle += slice
  }
  return pos
}

export function RelationshipGraph({ nodes, edges, truncated, onOpenCustomer }: {
  nodes: GNode[]; edges: GEdge[]; truncated?: boolean; onOpenCustomer?: (id: string) => void
}) {
  const { t, locale, fmtNum, fmtMoney } = useI18n()
  const [sel, setSel] = useState<{ node?: GNode; edge?: GEdge } | null>(null)
  const W = 900, H = 560
  const pos = useMemo(() => layout(nodes, edges, W, H), [nodes, edges])
  const label = (n: GNode) => (locale === "ar" && n.label_ar ? n.label_ar : n.label)
  const byId = useMemo(() => Object.fromEntries(nodes.map((n) => [n.id, n])), [nodes])
  return (
    <div className="col">
      <svg className="graph-svg" viewBox={`0 0 ${W} ${H}`} role="img" aria-label={t("graph.title")}>
        <defs>
          <marker id="arrow" viewBox="0 0 10 10" refX="18" refY="5" markerWidth="6" markerHeight="6" orient="auto-start-reverse">
            <path d="M 0 0 L 10 5 L 0 10 z" fill="var(--faint)" />
          </marker>
        </defs>
        {edges.map((e, i) => {
          const a = pos[e.source], b = pos[e.target]
          if (!a || !b) return null
          const dashed = e.kind.startsWith("identity") || e.verification_status === "unverified"
          const isSel = sel?.edge === e
          return (
            <g key={i}>
              <line x1={a.x} y1={a.y} x2={b.x} y2={b.y} stroke={isSel ? "var(--accent)" : "var(--line)"} strokeWidth={isSel ? 2.5 : 1.5}
                strokeDasharray={dashed ? "5 4" : undefined} markerEnd="url(#arrow)" />
              <line x1={a.x} y1={a.y} x2={b.x} y2={b.y} stroke="transparent" strokeWidth={14} style={{ cursor: "pointer" }}
                onClick={() => setSel({ edge: e })}>
                <title>{t(`graph.edge_${e.kind.startsWith("identity") ? "identity" : e.kind}`)}</title>
              </line>
            </g>
          )
        })}
        {nodes.map((n) => {
          const p = pos[n.id]
          if (!p) return null
          const isCenter = n.id === nodes[0]?.id
          const r = isCenter ? 26 : 18
          return (
            <g key={n.id} style={{ cursor: "pointer" }} onClick={() => setSel({ node: n })} tabIndex={0}
              onKeyDown={(e) => { if (e.key === "Enter") setSel({ node: n }) }}>
              <circle cx={p.x} cy={p.y} r={r} fill="var(--raised)" stroke={KIND_COLOR[n.kind] ?? "var(--line)"} strokeWidth={sel?.node === n ? 3.5 : 2} />
              <text x={p.x} y={p.y + r + 14} textAnchor="middle">{label(n).slice(0, 22)}</text>
              <title>{label(n)}</title>
            </g>
          )
        })}
      </svg>
      <div className="legend">
        {["customer", "person", "business", "counterparty"].map((k) => (
          <span key={k}><i style={{ background: KIND_COLOR[k] }} />{t(`graph.legend_${k}`)}</span>
        ))}
        <span className="faint">{t("graph.select")}</span>
        {truncated && <span className="chip warning"><Icon name="alert" />{t("graph.truncated")}</span>}
      </div>
      {sel?.node && (
        <div className="card">
          <div className="card-head">
            <h3>{label(sel.node)}</h3>
            {sel.node.verification_status && <StatusChip value={sel.node.verification_status} />}
            {sel.node.customer_id && onOpenCustomer && (
              <button className="btn sm right" onClick={() => onOpenCustomer(sel.node!.customer_id!)}><Icon name="chevron" />{t("common.open")}</button>
            )}
          </div>
          <p className="muted small">{t(`graph.legend_${sel.node.kind === "individual" ? "person" : sel.node.kind}`)}</p>
        </div>
      )}
      {sel?.edge && (
        <div className="card">
          <div className="card-head"><h3>{t(`graph.edge_${sel.edge.kind.startsWith("identity") ? "identity" : sel.edge.kind}`)}</h3></div>
          <dl className="kv">
            <dt>{t("common.source")}</dt><dd>{byId[sel.edge.source] ? label(byId[sel.edge.source]) : sel.edge.source}</dd>
            <dt>{t("trade.counterparty")}</dt><dd>{byId[sel.edge.target] ? label(byId[sel.edge.target]) : sel.edge.target}</dd>
            {sel.edge.ownership_pct != null && <><dt>{t("graph.edge_owns")}</dt><dd>{fmtNum(sel.edge.ownership_pct, 2)}%</dd></>}
            {sel.edge.ownership_pct === null && sel.edge.kind === "owns" && <><dt>{t("graph.edge_owns")}</dt><dd className="muted">{t("sig.relationship.ownership_unknown")}</dd></>}
            {sel.edge.count != null && <><dt>{t("common.total")}</dt><dd>{fmtNum(sel.edge.count)} · {fmtMoney(sel.edge.total_base ?? 0)}</dd></>}
            {sel.edge.score != null && <><dt>{t("idr.score")}</dt><dd className="mono">{fmtNum(sel.edge.score, 2)}</dd></>}
            {sel.edge.verification_status && <><dt>{t("field.verification_status")}</dt><dd><StatusChip value={sel.edge.verification_status} /></dd></>}
            {sel.edge.status && <><dt>{t("common.status")}</dt><dd><StatusChip value={sel.edge.status} /></dd></>}
          </dl>
          {sel.edge.verification_status === "unverified" && <p className="faint small" style={{ marginTop: 8 }}><Icon name="info" size={13} /> {t("sig.relationship.ownership_unknown")}</p>}
        </div>
      )}
    </div>
  )
}
