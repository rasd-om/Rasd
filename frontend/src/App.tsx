import { Navigate, Route, Routes } from "react-router-dom"
import { Layout, NAV, allowed } from "./components/Layout"
import { Forbidden, Loading, Toasts } from "./components/ui"
import { useI18n } from "./i18n"
import { useAuth, isReady } from "./lib/auth"
import { AlertsPage } from "./pages/Alerts"
import { CaseWorkspacePage } from "./pages/CaseWorkspace"
import { CasesPage, CommitteeQueuePage } from "./pages/Cases"
import { CustomerDetailPage } from "./pages/CustomerDetail"
import { CustomersPage } from "./pages/Customers"
import { DashboardPage } from "./pages/Dashboard"
import { IngestionPage, QualityPage } from "./pages/DataOps"
import { AuditPage, HealthPage, PoliciesPage, SimulationPage, UsersPage } from "./pages/Governance"
import { AssetsPage, BaselinesPage, IdentityReviewPage, TradePage } from "./pages/Investigation"
import { LoginPage, MfaSetupPage, PasswordChangePage } from "./pages/Login"
import { ReportDetailPage, ReportsPage } from "./pages/Reports"
import { BranchInboxPage, VerificationDetailPage, VerificationsPage } from "./pages/Verifications"

function Guard({ perm, anyPerm, children }: { perm?: string; anyPerm?: string[]; children: React.ReactNode }) {
  const { can } = useAuth()
  if (!allowed({ perm, anyPerm }, can)) return <Forbidden />
  return <>{children}</>
}

/** First screen the signed-in user is allowed to see (a branch officer starts at their inbox). */
function Home() {
  const { can } = useAuth()
  if (can("dashboard.read")) return <DashboardPage />
  for (const g of NAV) for (const i of g.items) if (allowed(i, can) && i.to !== "/") return <Navigate to={i.to} replace />
  return <Forbidden />
}

export default function App() {
  const { me, loading } = useAuth()
  const { t } = useI18n()
  if (loading) return <div className="login-wrap"><Loading rows={3} /><span className="sr-only">{t("common.loading")}</span></div>
  if (!me) return <><LoginPage /><Toasts /></>
  if (me.mfa_enabled && !me.mfa_passed) return <><LoginPage /><Toasts /></>
  if (me.must_change_password) return <><PasswordChangePage /><Toasts /></>
  if (me.mfa_setup_required) return <><MfaSetupPage /><Toasts /></>
  if (!isReady(me)) return <><LoginPage /><Toasts /></>
  return (
    <>
      <Routes>
        <Route element={<Layout />}>
          <Route path="/" element={<Home />} />
          <Route path="/customers" element={<Guard perm="customers.read"><CustomersPage /></Guard>} />
          <Route path="/customers/:id" element={<Guard perm="customers.read"><CustomerDetailPage /></Guard>} />
          <Route path="/identity" element={<Guard perm="identity.review"><IdentityReviewPage /></Guard>} />
          <Route path="/trade" element={<Guard perm="trade.read"><TradePage /></Guard>} />
          <Route path="/assets" element={<Guard perm="assets.read"><AssetsPage /></Guard>} />
          <Route path="/alerts" element={<Guard perm="alerts.read"><AlertsPage /></Guard>} />
          <Route path="/cases" element={<Guard anyPerm={["cases.read_all", "cases.read_assigned"]}><CasesPage /></Guard>} />
          <Route path="/cases/:id" element={<Guard anyPerm={["cases.read_all", "cases.read_assigned"]}><CaseWorkspacePage /></Guard>} />
          <Route path="/committee" element={<Guard perm="committee.decide"><CommitteeQueuePage /></Guard>} />
          <Route path="/verifications" element={<Guard perm="verification.review"><VerificationsPage /></Guard>} />
          <Route path="/verifications/:id" element={<Guard perm="verification.review"><VerificationDetailPage /></Guard>} />
          <Route path="/branch" element={<Guard perm="verification.respond"><BranchInboxPage /></Guard>} />
          <Route path="/baselines" element={<Guard perm="behavior.approve_baseline"><BaselinesPage /></Guard>} />
          <Route path="/reports" element={<Guard anyPerm={["reports.draft", "reports.approve"]}><ReportsPage /></Guard>} />
          <Route path="/reports/:id" element={<Guard anyPerm={["reports.draft", "reports.approve"]}><ReportDetailPage /></Guard>} />
          <Route path="/ingestion" element={<Guard perm="ingestion.manage"><IngestionPage /></Guard>} />
          <Route path="/quality" element={<Guard perm="quality.read"><QualityPage /></Guard>} />
          <Route path="/policies" element={<Guard perm="policies.read"><PoliciesPage /></Guard>} />
          <Route path="/simulation" element={<Guard perm="simulation.read"><SimulationPage /></Guard>} />
          <Route path="/audit" element={<Guard perm="audit.read"><AuditPage /></Guard>} />
          <Route path="/users" element={<Guard perm="users.manage"><UsersPage /></Guard>} />
          <Route path="/health" element={<Guard perm="system.health"><HealthPage /></Guard>} />
          <Route path="/login" element={<Navigate to="/" replace />} />
          <Route path="*" element={<Navigate to="/" replace />} />
        </Route>
      </Routes>
      <Toasts />
    </>
  )
}
