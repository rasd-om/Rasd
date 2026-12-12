import { useId, useState } from "react"
import { useI18n } from "../i18n"

export type Month = { month: string; credits: number; debits: number; credit_count: number; debit_count: number }

/** Monthly credits/debits with the declared profile line. Values are also available in the table below,
 *  so the information is never conveyed by colour alone. */
export function BehaviorChart({ months, declared }: { months: Month[]; declared?: number | null }) {
  const { t, fmtMoney, fmtDate } = useI18n()
  const [hover, setHover] = useState<number | null>(null)
  const id = useId()
  if (!months.length) return null
  const W = 760, H = 240, padL = 56, padB = 28, padT = 12
  const max = Math.max(declared ?? 0, ...months.map((m) => Math.max(m.credits, m.debits))) * 1.1 || 1
  const bw = (W - padL - 8) / months.length
  const y = (v: number) => padT + (H - padT - padB) * (1 - v / max)
  return (
    <div className="col" style={{ gap: 8 }}>
      <svg className="chart-svg" viewBox={`0 0 ${W} ${H}`} role="img" aria-labelledby={id}>
        <title id={id}>{t("beh.title")}</title>
        {[0, 0.5, 1].map((f) => (
          <g key={f}>
            <line x1={padL} x2={W - 4} y1={y(max * f)} y2={y(max * f)} stroke="var(--line-soft)" strokeWidth={1} />
            <text x={padL - 8} y={y(max * f) + 4} textAnchor="end">{Math.round(max * f).toLocaleString("en")}</text>
          </g>
        ))}
        {months.map((m, i) => {
          const x = padL + i * bw
          return (
            <g key={m.month} onMouseEnter={() => setHover(i)} onMouseLeave={() => setHover(null)}>
              <rect x={x + bw * 0.12} y={y(m.credits)} width={bw * 0.36} height={Math.max(1, H - padB - y(m.credits))} fill="var(--accent)" rx={2} />
              <rect x={x + bw * 0.52} y={y(m.debits)} width={bw * 0.36} height={Math.max(1, H - padB - y(m.debits))} fill="var(--info)" rx={2} />
              {hover === i && <rect x={x} y={padT} width={bw} height={H - padT - padB} fill="rgba(255,255,255,0.05)" />}
              {(i === 0 || i === months.length - 1 || i % 3 === 0) && (
                <text x={x + bw / 2} y={H - 8} textAnchor="middle">{m.month.slice(0, 7)}</text>
              )}
              <title>{`${m.month}: ${t("beh.credits")} ${Math.round(m.credits).toLocaleString("en")} / ${t("beh.debits")} ${Math.round(m.debits).toLocaleString("en")}`}</title>
            </g>
          )
        })}
        {declared ? (
          <>
            <line x1={padL} x2={W - 4} y1={y(declared)} y2={y(declared)} stroke="var(--warning)" strokeWidth={1.5} strokeDasharray="6 4" />
            <text x={W - 6} y={y(declared) - 5} textAnchor="end" style={{ fill: "var(--warning)" }}>{t("beh.declared")}</text>
          </>
        ) : null}
      </svg>
      <div className="legend">
        <span><i style={{ background: "var(--accent)" }} />{t("beh.credits")}</span>
        <span><i style={{ background: "var(--info)" }} />{t("beh.debits")}</span>
        {declared ? <span><i style={{ background: "var(--warning)" }} />{t("beh.declared")}: {fmtMoney(declared)}</span> : null}
      </div>
      {hover !== null && (
        <p className="small muted">{fmtDate(months[hover].month)} — {t("beh.credits")}: {fmtMoney(months[hover].credits)} ({months[hover].credit_count}) · {t("beh.debits")}: {fmtMoney(months[hover].debits)} ({months[hover].debit_count})</p>
      )}
    </div>
  )
}
