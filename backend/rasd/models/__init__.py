from rasd.models.base import Base, TenantScoped
from rasd.models.core import (
    AuditEvent,
    AuthSession,
    IdempotencyRecord,
    Job,
    ModelVersion,
    Notification,
    Policy,
    Tenant,
    User,
    UserRole,
)
from rasd.models.customers import (
    Account,
    ContextEvent,
    Counterparty,
    Customer,
    CustomerProfile,
    DigitalAssetEvent,
    Entity,
    EntityAlias,
    EntityLink,
    ScreeningEntry,
    Source,
    TradePayment,
    TradeRecord,
    Transaction,
)
from rasd.models.evaluation import ScenarioLabel
from rasd.models.workflow import (
    AgentResult,
    Alert,
    AnalysisRun,
    Approval,
    BehaviorSnapshot,
    BenchmarkResult,
    Case,
    CaseAlert,
    CaseAssignment,
    CaseEvent,
    CaseNote,
    CaseTask,
    CommitteeDecision,
    DataQualityIssue,
    Document,
    Evidence,
    ExportRecord,
    IdentityCandidate,
    IngestionBatch,
    IngestionError,
    Report,
    ReportVersion,
    RiskAssessment,
    SimulationRun,
    VerificationRequest,
    VerificationResponse,
)

__all__ = [n for n in dir() if not n.startswith("_")]

TENANT_TABLES = sorted(
    t.name for t in Base.metadata.sorted_tables if t.schema is None and "tenant_id" in t.c and t.name != "audit_events"
)


def _apply_server_defaults() -> None:
    """Mirror scalar Python defaults as database defaults so raw SQL / COPY loads stay valid."""
    from sqlalchemy import Boolean, DefaultClause, Integer, String, text

    for table in Base.metadata.tables.values():
        for col in table.columns:
            d = col.default
            if d is None or col.server_default is not None or not d.is_scalar:
                continue
            v = d.arg
            if isinstance(col.type, Boolean):
                col.server_default = DefaultClause(text("true" if v else "false"))
            elif isinstance(col.type, Integer):
                col.server_default = DefaultClause(text(str(int(v))))
            elif isinstance(col.type, String):
                col.server_default = DefaultClause(text("'" + str(v).replace("'", "''") + "'"))


_apply_server_defaults()
