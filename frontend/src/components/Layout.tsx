import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query"
import { useEffect, useRef, useState } from "react"
import { NavLink, Outlet, useLocation, useNavigate } from "react-router-dom"
import { api, DEMO } from "../api/client"
import { useI18n } from "../i18n"
import { useAuth } from "../lib/auth"
import { Icon } from "./Icon"
import { Logo } from "./Logo"

type NavItem = { to: string; label: string; icon: string; perm?: string; anyPerm?: string[] }

export const NAV: { group: string; items: NavItem[] }[] = [
  { group: "nav.overview", items: [{ to: "/", label: "nav.dashboard", icon: "dashboard", perm: "dashboard.read" }] },
  {
    group: "nav.investigation",
    items: [
      { to: "/customers", label: "nav.customers", icon: "users", perm: "customers.read" },
      { to: "/identity", label: "nav.identity", icon: "id", perm: "identity.review" },
      { to: "/trade", label: "nav.trade", icon: "trade", perm: "trade.read" },
      { to: "/assets", label: "nav.assets", icon: "coin", perm: "assets.read" },
    ],
  },
  {
    group: "nav.workflow",
    items: [
      { to: "/alerts", label: "nav.alerts", icon: "alert", perm: "alerts.read" },
      { to: "/cases", label: "nav.cases", icon: "folder", anyPerm: ["cases.read_all", "cases.read_assigned"] },
      { to: "/committee", label: "nav.committee", icon: "gavel", perm: "committee.decide" },
      { to: "/verifications", label: "nav.verifications", icon: "checkCircle", perm: "verification.review" },
      { to: "/branch", label: "nav.branch", icon: "inbox", perm: "verification.respond" },
      { to: "/baselines", label: "nav.baselines", icon: "activity", perm: "behavior.approve_baseline" },
      { to: "/reports", label: "nav.reports", icon: "file", anyPerm: ["reports.draft", "reports.approve"] },
    ],
  },
  {
    group: "nav.data",
    items: [
      { to: "/ingestion", label: "nav.ingestion", icon: "upload", perm: "ingestion.manage" },
      { to: "/quality", label: "nav.quality", icon: "database", perm: "quality.read" },
    ],
  },
  {
    group: "nav.governance",
    items: [
      { to: "/policies", label: "nav.policies", icon: "sliders", perm: "policies.read" },
      { to: "/simulation", label: "nav.simulation", icon: "flask", perm: "simulation.read" },
      { to: "/audit", label: "nav.audit", icon: "shield", perm: "audit.read" },
      { to: "/users", label: "nav.users", icon: "user", perm: "users.manage" },
      { to: "/health", label: "nav.health", icon: "heart", perm: "system.health" },
    ],
  },
]

export function allowed(item: { perm?: string; anyPerm?: string[] }, can: (p: string) => boolean): boolean {
  if (item.perm) return can(item.perm)
  if (item.anyPerm) return item.anyPerm.some(can)
  return true
}

type Notif = { id: string; title_key: string; params: Record<string, unknown>; link: string | null; read_at: string | null; created_at: string }

function Notifications() {
  const { t, fmtDate } = useI18n()
  const [open, setOpen] = useState(false)
  const nav = useNavigate()
  const qc = useQueryClient()
  const ref = useRef<HTMLDivElement>(null)
  const q = useQuery({ queryKey: ["notifications"], queryFn: () => api<{ items: Notif[]; unread: number }>("/notifications"), refetchInterval: 30_000 })
  const read = useMutation({ mutationFn: (ids?: string[]) => api("/notifications/read", { body: ids ?? [] }), onSuccess: () => qc.invalidateQueries({ queryKey: ["notifications"] }) })
  useEffect(() => {
    const h = (e: MouseEvent) => { if (ref.current && !ref.current.contains(e.target as Node)) setOpen(false) }
    document.addEventListener("mousedown", h)
    return () => document.removeEventListener("mousedown", h)
  }, [])
  const unread = q.data?.unread ?? 0
  return (
    <div ref={ref} style={{ position: "relative" }}>
      <button className="btn ghost icon-btn" aria-label={`${t("common.notifications")} (${unread})`} aria-expanded={open} onClick={() => setOpen(!open)}>
        <Icon name="bell" />
        {unread > 0 && <span className="nav-count" style={{ marginInlineStart: -6 }}>{unread}</span>}
      </button>
      {open && (
        <div className="card raised" style={{ position: "absolute", insetInlineEnd: 0, top: 44, width: 360, maxHeight: 440, overflowY: "auto", zIndex: 50 }}>
          <div className="row" style={{ marginBottom: 8 }}>
            <h3>{t("common.notifications")}</h3>
            {unread > 0 && <button className="btn sm ghost right" onClick={() => read.mutate(undefined)}>{t("common.mark_all_read")}</button>}
          </div>
          {!q.data?.items.length ? <p className="muted small">{t("common.no_notifications")}</p> : (
            <div className="list">
              {q.data.items.map((n) => (
                <button key={n.id} className="list-item" style={{ textAlign: "start", cursor: "pointer", color: "inherit", font: "inherit", opacity: n.read_at ? 0.65 : 1 }}
                  onClick={() => { read.mutate([n.id]); setOpen(false); if (n.link) nav(n.link) }}>
                  <Icon name={n.read_at ? "check" : "bell"} />
                  <span className="col" style={{ gap: 2 }}>
                    <span>{t(n.title_key, n.params)}</span>
                    <span className="faint small">{fmtDate(n.created_at, true)}</span>
                  </span>
                </button>
              ))}
            </div>
          )}
        </div>
      )}
    </div>
  )
}

export function Layout() {
  const { t, locale, setLocale } = useI18n()
  const { me, can } = useAuth()
  const qc = useQueryClient()
  const nav = useNavigate()
  const loc = useLocation()
  // Narrow screens show the sidebar as a drawer; it closes whenever the route changes.
  const [drawer, setDrawer] = useState(false)
  useEffect(() => setDrawer(false), [loc.pathname])
  useEffect(() => {
    const onKey = (e: KeyboardEvent) => { if (e.key === "Escape") setDrawer(false) }
    document.addEventListener("keydown", onKey)
    return () => document.removeEventListener("keydown", onKey)
  }, [])
  if (!me) return null
  const name = locale === "ar" && me.display_name_ar ? me.display_name_ar : me.display_name
  const tenantName = locale === "ar" && me.tenant.name_ar ? me.tenant.name_ar : me.tenant.name
  return (
    <div className="app">
      <a href="#main" className="sr-only">Skip to content</a>
      {drawer && <div className="nav-backdrop" onClick={() => setDrawer(false)} aria-hidden="true" />}
      <nav className={`sidebar ${drawer ? "open" : ""}`} aria-label="Main" aria-hidden={undefined}>
        <div className="brand">
          <Logo size={34} />
          <div className="col" style={{ gap: 0 }}>
            <span className="brand-name">{t("app.name")}</span>
            <span className="brand-sub">{t("app.tagline")}</span>
          </div>
        </div>
        {NAV.map((g) => {
          const items = g.items.filter((i) => allowed(i, can))
          if (!items.length) return null
          return (
            <div key={g.group} className="nav-group">
              <div className="nav-group-title">{t(g.group)}</div>
              {items.map((i) => (
                <NavLink key={i.to} to={i.to} end={i.to === "/"} className={({ isActive }) => `nav-link ${isActive ? "active" : ""}`}>
                  <Icon name={i.icon} className="nav-ico" />
                  {t(i.label)}
                </NavLink>
              ))}
            </div>
          )
        })}
      </nav>
      <div className="main">
        {(DEMO || me.tenant.is_synthetic) && (
          <div className="synthetic-banner" role="note">
            <Icon name="flask" size={15} />{t(DEMO ? "demo.banner" : "app.synthetic_banner")}
            {/* compared inline (not via DEMO) so the bundler can drop this import from the normal build */}
            {import.meta.env.VITE_DEMO === "1" && (
              <button className="btn sm ghost right" style={{ color: "inherit" }} onClick={async () => {
                const { resetDemo } = await import("../demo/server")
                resetDemo()
                window.location.assign(import.meta.env.BASE_URL)
              }}><Icon name="refresh" size={14} />{t("demo.reset")}</button>
            )}
          </div>
        )}
        <header className="topbar">
          <button className="btn ghost icon-btn nav-toggle" aria-label={t("nav.menu")} aria-expanded={drawer}
            onClick={() => setDrawer((d) => !d)}>
            <Icon name={drawer ? "x" : "menu"} />
          </button>
          <span className="tenant-pill"><Icon name="shield" size={16} />{tenantName}</span>
          <span className="spacer" />
          <button className="btn ghost sm" onClick={() => setLocale(locale === "ar" ? "en" : "ar")} lang={locale === "ar" ? "en" : "ar"}>
            <Icon name="globe" size={16} />{t("common.language")}
          </button>
          <Notifications />
          <span className="row" style={{ gap: 6 }}>
            <Icon name="user" size={16} />
            <span className="col" style={{ gap: 0, lineHeight: 1.2 }}>
              <span>{name}</span>
              <span className="faint small">{me.roles.map((r) => t(`role.${r}`)).join("، ")}</span>
            </span>
          </span>
          <button className="btn ghost icon-btn" aria-label={t("common.logout")} title={t("common.logout")} onClick={async () => {
            await api("/auth/logout", { method: "POST" }).catch(() => {})
            qc.clear()
            nav("/login")
            window.location.reload()
          }}><Icon name="logout" /></button>
        </header>
        <main id="main" className="content"><Outlet /></main>
      </div>
    </div>
  )
}
