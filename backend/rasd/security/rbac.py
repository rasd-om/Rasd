"""Role-based access control. Deny by default; every route declares the permission it needs and
services additionally enforce tenant, assignment and separation-of-duties rules."""

from __future__ import annotations

from enum import StrEnum


class Role(StrEnum):
    PLATFORM_OPERATOR = "platform_operator"
    INSTITUTION_ADMIN = "institution_admin"
    BRANCH_OFFICER = "branch_officer"
    ANALYST = "analyst"
    SENIOR_ANALYST = "senior_analyst"
    COMPLIANCE_MANAGER = "compliance_manager"
    COMMITTEE_MEMBER = "committee_member"
    AUDITOR = "auditor"
    SIMULATION_OPERATOR = "simulation_operator"


class P(StrEnum):
    DASHBOARD_READ = "dashboard.read"
    CUSTOMERS_READ = "customers.read"
    CUSTOMERS_REQUEST_UPDATE = "customers.request_update"
    PII_REVEAL = "pii.reveal"
    PROFILES_APPROVE = "profiles.approve"
    IDENTITY_REVIEW = "identity.review"
    GRAPH_READ = "graph.read"
    BEHAVIOR_READ = "behavior.read"
    BEHAVIOR_APPROVE_BASELINE = "behavior.approve_baseline"
    CONTEXT_VERIFY = "context.verify"
    TRADE_READ = "trade.read"
    TRADE_REVIEW = "trade.review"
    ASSETS_READ = "assets.read"
    ALERTS_READ = "alerts.read"
    ALERTS_MANAGE = "alerts.manage"
    CASES_READ_ASSIGNED = "cases.read_assigned"
    CASES_READ_ALL = "cases.read_all"
    CASES_WORK = "cases.work"
    CASES_ASSIGN = "cases.assign"
    CASES_APPROVE = "cases.approve"
    COMMITTEE_DECIDE = "committee.decide"
    VERIFICATION_REQUEST = "verification.request"
    VERIFICATION_RESPOND = "verification.respond"
    VERIFICATION_REVIEW = "verification.review"
    REPORTS_DRAFT = "reports.draft"
    REPORTS_APPROVE = "reports.approve"
    REPORTS_EXPORT = "reports.export"
    AUDIT_READ = "audit.read"
    USERS_MANAGE = "users.manage"
    POLICIES_READ = "policies.read"
    POLICIES_PROPOSE = "policies.propose"
    POLICIES_APPROVE = "policies.approve"
    INGESTION_MANAGE = "ingestion.manage"
    QUALITY_READ = "quality.read"
    QUALITY_MANAGE = "quality.manage"
    ANALYSIS_RUN = "analysis.run"
    SIMULATION_RUN = "simulation.run"
    SIMULATION_READ = "simulation.read"
    SYSTEM_HEALTH = "system.health"
    JOBS_RETRY = "jobs.retry"
    DOCUMENTS_UPLOAD = "documents.upload"
    DATA_EXPORT = "data.export"


_INVESTIGATE = {
    P.DASHBOARD_READ, P.CUSTOMERS_READ, P.GRAPH_READ, P.BEHAVIOR_READ, P.TRADE_READ, P.ASSETS_READ, P.ALERTS_READ,
    P.QUALITY_READ, P.POLICIES_READ, P.SIMULATION_READ, P.DOCUMENTS_UPLOAD,
}

ROLE_PERMISSIONS: dict[Role, frozenset[P]] = {
    Role.PLATFORM_OPERATOR: frozenset({P.SYSTEM_HEALTH, P.JOBS_RETRY}),
    Role.INSTITUTION_ADMIN: frozenset(
        {P.DASHBOARD_READ, P.USERS_MANAGE, P.INGESTION_MANAGE, P.QUALITY_READ, P.POLICIES_READ, P.SYSTEM_HEALTH,
         P.JOBS_RETRY, P.SIMULATION_READ}
    ),
    Role.BRANCH_OFFICER: frozenset({P.VERIFICATION_RESPOND, P.DOCUMENTS_UPLOAD}),
    Role.ANALYST: frozenset(
        _INVESTIGATE
        | {P.CUSTOMERS_REQUEST_UPDATE, P.PROFILES_APPROVE, P.IDENTITY_REVIEW, P.CONTEXT_VERIFY, P.TRADE_REVIEW,
           P.CASES_READ_ASSIGNED, P.CASES_WORK, P.VERIFICATION_REQUEST, P.VERIFICATION_REVIEW, P.REPORTS_DRAFT,
           P.ANALYSIS_RUN, P.QUALITY_MANAGE}
    ),
    Role.SENIOR_ANALYST: frozenset(
        _INVESTIGATE
        | {P.CUSTOMERS_REQUEST_UPDATE, P.PROFILES_APPROVE, P.IDENTITY_REVIEW, P.CONTEXT_VERIFY, P.TRADE_REVIEW,
           P.CASES_READ_ASSIGNED, P.CASES_READ_ALL, P.CASES_WORK, P.CASES_ASSIGN, P.ALERTS_MANAGE,
           P.VERIFICATION_REQUEST, P.VERIFICATION_REVIEW, P.REPORTS_DRAFT, P.ANALYSIS_RUN, P.QUALITY_MANAGE,
           P.BEHAVIOR_APPROVE_BASELINE, P.INGESTION_MANAGE, P.PII_REVEAL}
    ),
    Role.COMPLIANCE_MANAGER: frozenset(
        _INVESTIGATE
        | {P.CASES_READ_ALL, P.CASES_ASSIGN, P.CASES_APPROVE, P.ALERTS_MANAGE, P.REPORTS_APPROVE, P.REPORTS_EXPORT,
           P.AUDIT_READ, P.POLICIES_PROPOSE, P.POLICIES_APPROVE, P.BEHAVIOR_APPROVE_BASELINE, P.PROFILES_APPROVE,
           P.VERIFICATION_REVIEW, P.ANALYSIS_RUN, P.QUALITY_MANAGE, P.INGESTION_MANAGE, P.PII_REVEAL,
           P.DATA_EXPORT}
    ),
    Role.COMMITTEE_MEMBER: frozenset({P.DASHBOARD_READ, P.COMMITTEE_DECIDE, P.CASES_READ_ASSIGNED}),
    Role.AUDITOR: frozenset({P.AUDIT_READ, P.POLICIES_READ}),
    Role.SIMULATION_OPERATOR: frozenset({P.SIMULATION_RUN, P.SIMULATION_READ, P.DASHBOARD_READ, P.POLICIES_READ}),
}

# Roles allowed in a given kind of tenant.
PLATFORM_ONLY_ROLES = {Role.PLATFORM_OPERATOR}
SYNTHETIC_ONLY_ROLES = {Role.SIMULATION_OPERATOR}
PRIVILEGED_ROLES = {Role.INSTITUTION_ADMIN, Role.COMPLIANCE_MANAGER, Role.PLATFORM_OPERATOR, Role.SENIOR_ANALYST}


def permissions_for(roles: list[str]) -> frozenset[P]:
    perms: set[P] = set()
    for r in roles:
        try:
            perms |= ROLE_PERMISSIONS[Role(r)]
        except ValueError:
            continue
    return frozenset(perms)


def role_allowed_in_tenant(role: Role, *, is_platform: bool, is_synthetic: bool) -> bool:
    if is_platform:
        return role in PLATFORM_ONLY_ROLES
    if role in PLATFORM_ONLY_ROLES:
        return False
    if role in SYNTHETIC_ONLY_ROLES and not is_synthetic:
        return False
    return True
