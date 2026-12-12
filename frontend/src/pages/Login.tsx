import { useState, type FormEvent } from "react"
import { api, ApiError, DEMO } from "../api/client"
import { Icon } from "../components/Icon"
import { Logo } from "../components/Logo"
import { errorMessage } from "../components/ui"
import { useI18n } from "../i18n"
import { useAuth } from "../lib/auth"

function Shell({ children, title }: { children: React.ReactNode; title: string }) {
  const { t, locale, setLocale } = useI18n()
  return (
    <div className="login-wrap">
      <main className="login-card">
        <div className="login-logo">
          <Logo size={72} />
          <div style={{ textAlign: "center" }}>
            <div className="brand-name" style={{ fontSize: 20 }}>{t("app.name")}</div>
            <div className="muted small">{t("app.tagline")}</div>
          </div>
        </div>
        <h1 style={{ textAlign: "center", fontSize: 18 }}>{title}</h1>
        {children}
        <div className="row" style={{ justifyContent: "space-between" }}>
          <span className="faint small"><Icon name="lock" size={13} /> {t("login.notice")}</span>
          <button className="btn ghost sm" onClick={() => setLocale(locale === "ar" ? "en" : "ar")}><Icon name="globe" size={14} />{t("common.language")}</button>
        </div>
      </main>
    </div>
  )
}

export function LoginPage() {
  const { t } = useI18n()
  const { me, refresh } = useAuth()
  const [username, setUsername] = useState("")
  const [password, setPassword] = useState("")
  const [code, setCode] = useState("")
  const [err, setErr] = useState<string | null>(null)
  const [busy, setBusy] = useState(false)
  const [mfaStage, setMfaStage] = useState(false)

  const pendingMfa = mfaStage || (me && me.mfa_enabled && !me.mfa_passed)

  async function submit(e: FormEvent) {
    e.preventDefault()
    setBusy(true); setErr(null)
    try {
      const r = await api<{ mfa_required: boolean }>("/auth/login", { body: { username, password } })
      setPassword("")
      if (r.mfa_required) setMfaStage(true)
      await refresh()
    } catch (ex) {
      if (ex instanceof ApiError && ex.status === 423) setErr(t("login.locked"))
      else if (ex instanceof ApiError && ex.status === 429) setErr(t("login.rate_limited"))
      else if (ex instanceof ApiError && ex.status === 401) setErr(t("login.invalid"))
      else setErr(errorMessage(t, ex))
    } finally { setBusy(false) }
  }

  async function verify(e: FormEvent) {
    e.preventDefault()
    setBusy(true); setErr(null)
    try {
      await api("/auth/mfa/verify", { body: { code } })
      setMfaStage(false)
      await refresh()
    } catch (ex) { setErr(errorMessage(t, ex)) } finally { setBusy(false); setCode("") }
  }

  if (pendingMfa) {
    return (
      <Shell title={t("login.mfa_title")}>
        <form className="col" onSubmit={verify}>
          <p className="muted">{t("login.mfa_hint")}</p>
          <label className="field">{t("login.mfa_code")}
            <input className="input mono" inputMode="numeric" autoComplete="one-time-code" pattern="\d{6}" maxLength={6} value={code}
              onChange={(e) => setCode(e.target.value.replace(/\D/g, ""))} required autoFocus />
          </label>
          {err && <p className="form-error" role="alert"><Icon name="alert" />{err}</p>}
          <button className="btn primary" disabled={busy || code.length !== 6}>{t("login.verify")}</button>
        </form>
      </Shell>
    )
  }

  return (
    <Shell title={t("login.title")}>
      <form className="col" onSubmit={submit}>
        <label className="field">{t("login.username")}
          <input className="input" autoComplete="username" value={username} onChange={(e) => setUsername(e.target.value)} required autoFocus maxLength={80} />
        </label>
        <label className="field">{t("login.password")}
          <input className="input" type="password" autoComplete="current-password" value={password} onChange={(e) => setPassword(e.target.value)} required maxLength={256} />
        </label>
        {err && <p className="form-error" role="alert"><Icon name="alert" />{err}</p>}
        <button className="btn primary" disabled={busy}>{t("login.submit")}</button>
      </form>
      {DEMO && <DemoAccounts onPick={(u) => { setUsername(u); setPassword("demo"); setErr(null) }} />}
    </Shell>
  )
}

const DEMO_ACCOUNTS: [string, string][] = [
  ["manager1", "role.compliance_manager"], ["analyst1", "role.analyst"], ["analyst2", "role.analyst"], ["senior1", "role.senior_analyst"],
  ["branch1", "role.branch_officer"], ["auditor1", "role.auditor"], ["committee1", "role.committee_member"],
  ["admin", "role.institution_admin"], ["simop1", "role.simulation_operator"], ["manager2", "role.compliance_manager"],
]

function DemoAccounts({ onPick }: { onPick: (username: string) => void }) {
  const { t } = useI18n()
  return (
    <div className="col" style={{ gap: 8, borderTop: "1px solid var(--line-soft)", paddingTop: 16 }}>
      <h2 style={{ fontSize: 14 }}>{t("demo.accounts")}</h2>
      <p className="muted small">{t("demo.hint")} <code>demo</code></p>
      <div className="row" style={{ gap: 6 }}>
        {DEMO_ACCOUNTS.map(([u, role]) => (
          <button key={u} type="button" className="chip" style={{ cursor: "pointer" }} onClick={() => onPick(u)} title={t(role)}>
            <Icon name="user" />{u}<span className="faint">· {t(role)}</span>
          </button>
        ))}
      </div>
      <p className="faint small"><Icon name="flask" size={13} /> {t("demo.notice")}</p>
    </div>
  )
}

export function PasswordChangePage() {
  const { t } = useI18n()
  const { refresh } = useAuth()
  const [cur, setCur] = useState("")
  const [n1, setN1] = useState("")
  const [n2, setN2] = useState("")
  const [err, setErr] = useState<string | null>(null)
  const [busy, setBusy] = useState(false)
  return (
    <Shell title={t("login.change_password")}>
      <form className="col" onSubmit={async (e) => {
        e.preventDefault()
        if (n1 !== n2) { setErr(t("login.passwords_differ")); return }
        setBusy(true); setErr(null)
        try { await api("/auth/password", { body: { current_password: cur, new_password: n1 } }); await refresh() }
        catch (ex) {
          const probs = ex instanceof ApiError ? (ex.details as { problems?: string[] })?.problems : undefined
          setErr(probs?.length ? `${errorMessage(t, ex)} (${probs.join(", ")})` : errorMessage(t, ex))
        } finally { setBusy(false) }
      }}>
        <p className="muted small">{t("login.change_password_hint")}</p>
        <label className="field">{t("login.current_password")}<input className="input" type="password" autoComplete="current-password" value={cur} onChange={(e) => setCur(e.target.value)} required /></label>
        <label className="field">{t("login.new_password")}<input className="input" type="password" autoComplete="new-password" value={n1} onChange={(e) => setN1(e.target.value)} required minLength={12} /></label>
        <label className="field">{t("login.confirm_password")}<input className="input" type="password" autoComplete="new-password" value={n2} onChange={(e) => setN2(e.target.value)} required minLength={12} /></label>
        {err && <p className="form-error" role="alert"><Icon name="alert" />{err}</p>}
        <button className="btn primary" disabled={busy}>{t("common.save")}</button>
      </form>
    </Shell>
  )
}

export function MfaSetupPage() {
  const { t } = useI18n()
  const { refresh } = useAuth()
  const [setup, setSetup] = useState<{ secret: string; otpauth_uri: string } | null>(null)
  const [code, setCode] = useState("")
  const [err, setErr] = useState<string | null>(null)
  return (
    <Shell title={t("login.mfa_setup_title")}>
      <p className="muted small">{t("login.mfa_setup_hint")}</p>
      {!setup ? (
        <button className="btn primary" onClick={async () => {
          try { setSetup(await api("/auth/mfa/setup", { method: "POST" })) } catch (ex) { setErr(errorMessage(t, ex)) }
        }}>{t("common.next")}</button>
      ) : (
        <form className="col" onSubmit={async (e) => {
          e.preventDefault()
          try { await api("/auth/mfa/enable", { body: { code } }); await refresh() } catch (ex) { setErr(errorMessage(t, ex)); setCode("") }
        }}>
          <label className="field">{t("login.mfa_secret")}<code className="input" style={{ userSelect: "all", direction: "ltr" }}>{setup.secret}</code></label>
          <label className="field">{t("login.mfa_code")}
            <input className="input mono" inputMode="numeric" autoComplete="one-time-code" maxLength={6} value={code} onChange={(e) => setCode(e.target.value.replace(/\D/g, ""))} required />
          </label>
          <button className="btn primary" disabled={code.length !== 6}>{t("login.verify")}</button>
        </form>
      )}
      {err && <p className="form-error" role="alert"><Icon name="alert" />{err}</p>}
    </Shell>
  )
}
