import { keepPreviousData, useQuery } from "@tanstack/react-query"
import { useState, type ReactNode } from "react"
import { api, qs, type Page } from "../api/client"
import { useI18n } from "../i18n"
import { Icon } from "./Icon"
import { Empty, ErrorState, Loading } from "./ui"

export type Column<T> = { key: string; label: string; render: (row: T) => ReactNode; sort?: string; width?: string }

/** Server-paginated table: cursor paging, server-side sorting, loading/empty/error/permission states. */
export function DataTable<T extends { id?: string | number }>({ path, params, columns, defaultSort, onRowClick, rowKey, empty, selectable, selected, onSelect, pageSize = 25 }: {
  path: string
  params?: Record<string, string | number | boolean | null | undefined>
  columns: Column<T>[]
  defaultSort?: string
  onRowClick?: (row: T) => void
  rowKey?: (row: T) => string
  empty?: string
  selectable?: boolean
  selected?: Set<string>
  onSelect?: (ids: Set<string>) => void
  pageSize?: number
}) {
  const { t, fmtNum } = useI18n()
  const [cursors, setCursors] = useState<(string | null)[]>([null])
  const [sort, setSort] = useState<string | undefined>(defaultSort)
  const cursor = cursors[cursors.length - 1]
  const key = JSON.stringify(params ?? {})
  const [lastKey, setLastKey] = useState(key)
  if (key !== lastKey) { setLastKey(key); setCursors([null]) }
  const q = useQuery({
    queryKey: [path, params, sort, cursor],
    queryFn: () => api<Page<T>>(path + qs({ ...(params ?? {}), sort, cursor, limit: pageSize })),
    placeholderData: keepPreviousData,
  })
  const getKey = rowKey ?? ((r: T) => String(r.id))
  if (q.isLoading) return <Loading rows={6} />
  if (q.error) return <ErrorState error={q.error} onRetry={() => q.refetch()} />
  const data = q.data!
  if (!data.items.length) return <Empty message={empty} />
  const start = (cursors.length - 1) * pageSize
  const toggleSort = (s?: string) => {
    if (!s) return
    setCursors([null])
    setSort(sort === s ? `-${s}` : sort === `-${s}` ? s : `-${s}`)
  }
  const allIds = data.items.map(getKey)
  const allSelected = selectable && allIds.every((id) => selected?.has(id))
  return (
    <div>
      <div className="table-wrap" aria-busy={q.isFetching}>
        <table className="table">
          <thead>
            <tr>
              {selectable && (
                <th style={{ width: 36 }}>
                  <input type="checkbox" aria-label={t("common.all")} checked={!!allSelected} onChange={() => {
                    const n = new Set(selected)
                    allIds.forEach((id) => (allSelected ? n.delete(id) : n.add(id)))
                    onSelect?.(n)
                  }} />
                </th>
              )}
              {columns.map((c) => (
                <th key={c.key} style={c.width ? { width: c.width } : undefined}
                  aria-sort={c.sort && sort?.replace("-", "") === c.sort ? (sort.startsWith("-") ? "descending" : "ascending") : undefined}>
                  {c.sort ? (
                    <button onClick={() => toggleSort(c.sort)}>
                      {c.label}
                      {sort?.replace("-", "") === c.sort && <Icon name="chevronDown" size={12} className={sort.startsWith("-") ? "" : "flip-y"} />}
                    </button>
                  ) : c.label}
                </th>
              ))}
            </tr>
          </thead>
          <tbody>
            {data.items.map((row) => {
              const id = getKey(row)
              return (
                <tr key={id} className={onRowClick ? "clickable" : ""} onClick={onRowClick ? () => onRowClick(row) : undefined}
                  tabIndex={onRowClick ? 0 : undefined} onKeyDown={onRowClick ? (e) => { if (e.key === "Enter") onRowClick(row) } : undefined}>
                  {selectable && (
                    <td onClick={(e) => e.stopPropagation()}>
                      <input type="checkbox" aria-label={id} checked={!!selected?.has(id)} onChange={() => {
                        const n = new Set(selected)
                        if (n.has(id)) n.delete(id); else n.add(id)
                        onSelect?.(n)
                      }} />
                    </td>
                  )}
                  {columns.map((c) => <td key={c.key}>{c.render(row)}</td>)}
                </tr>
              )
            })}
          </tbody>
        </table>
      </div>
      <div className="pager">
        <span>{fmtNum(start + 1)}–{fmtNum(start + data.items.length)} {t("common.of")} {fmtNum(data.total)}</span>
        <span className="right row">
          <button className="btn sm" disabled={cursors.length <= 1} onClick={() => setCursors((c) => c.slice(0, -1))}>{t("common.previous")}</button>
          <button className="btn sm" disabled={!data.next_cursor} onClick={() => setCursors((c) => [...c, data.next_cursor])}>{t("common.next")}</button>
        </span>
      </div>
    </div>
  )
}
