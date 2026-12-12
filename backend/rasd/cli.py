"""Administrative command line. Run with: python -m rasd.cli <command>

Secrets (bootstrap passwords, database credentials) are read from the environment only.
"""

from __future__ import annotations

import argparse
import json
import logging
import os
import sys
import uuid
from datetime import UTC, date, datetime

from sqlalchemy import func, text

from rasd.config import get_settings
from rasd.db import get_owner_engine, new_session
from rasd.security.crypto import hash_password, password_problems
from rasd.security.rbac import Role

DEMO_USERS = [
    # username, display name, display name (ar), roles, branch
    ("admin", "Institution Administrator", "مدير النظام", [Role.INSTITUTION_ADMIN], None),
    ("analyst1", "Analyst One", "المحلل الأول", [Role.ANALYST], None),
    ("analyst2", "Analyst Two", "المحلل الثاني", [Role.ANALYST], None),
    ("senior1", "Senior Analyst", "محلل أول", [Role.SENIOR_ANALYST], None),
    ("manager1", "Compliance Manager", "مدير الامتثال", [Role.COMPLIANCE_MANAGER], None),
    ("manager2", "Deputy Compliance Manager", "نائب مدير الامتثال", [Role.COMPLIANCE_MANAGER], None),
    ("committee1", "Committee Member One", "عضو اللجنة الأول", [Role.COMMITTEE_MEMBER], None),
    ("committee2", "Committee Member Two", "عضو اللجنة الثاني", [Role.COMMITTEE_MEMBER], None),
    ("committee3", "Committee Member Three", "عضو اللجنة الثالث", [Role.COMMITTEE_MEMBER], None),
    ("branch1", "Branch Officer B001", "موظف فرع B001", [Role.BRANCH_OFFICER], "B001"),
    ("branch2", "Branch Officer B002", "موظف فرع B002", [Role.BRANCH_OFFICER], "B002"),
    ("auditor1", "Internal Auditor", "المدقق الداخلي", [Role.AUDITOR], None),
    ("simop1", "Simulation Operator", "مشغل المحاكاة", [Role.SIMULATION_OPERATOR], None),
]


def _password() -> str:
    pw = os.environ.get("RASD_BOOTSTRAP_PASSWORD")
    if not pw:
        sys.exit("RASD_BOOTSTRAP_PASSWORD must be set (no default credentials exist)")
    problems = password_problems(pw)
    if problems:
        sys.exit(f"RASD_BOOTSTRAP_PASSWORD rejected by password policy: {problems}")
    return pw


def create_tenant(conn, code: str, name: str, name_ar: str, *, synthetic: bool, platform: bool = False,
                  institution_type: str = "bank") -> uuid.UUID:
    row = conn.execute(text("SELECT id FROM tenants WHERE code = :c"), {"c": code}).first()
    if row:
        return row[0]
    tid = uuid.uuid4()
    conn.execute(text(
        "INSERT INTO tenants (id, code, name, name_ar, institution_type, jurisdiction, base_currency, status, is_synthetic, "
        "is_platform, settings) VALUES (:id,:code,:name,:ar,:it,'OM','OMR','active',:syn,:plat,'{}')"),
        {"id": tid, "code": code, "name": name, "ar": name_ar, "it": institution_type, "syn": synthetic, "plat": platform})
    from rasd.services.policy import default_policy

    conn.execute(text(
        "INSERT INTO policies (id, tenant_id, name, version, status, config, change_reason, activated_at) "
        "VALUES (:id,:t,'fusion',1,'active',:cfg,'Initial engineering baseline (synthetic environment)', now())"),
        {"id": uuid.uuid4(), "t": tid, "cfg": json.dumps(default_policy())})
    return tid


def create_user(conn, tenant_id: uuid.UUID, username: str, display: str, display_ar: str, roles: list[Role], branch: str | None,
                pw_hash: str, prefix: str = "") -> None:
    uname = (prefix + username).lower()
    if conn.execute(text("SELECT 1 FROM users WHERE username = :u"), {"u": uname}).first():
        return
    uid = uuid.uuid4()
    conn.execute(text(
        "INSERT INTO users (id, tenant_id, username, display_name, display_name_ar, password_hash, password_changed_at, "
        "must_change_password, active, mfa_enabled, failed_attempts, branch_code, locale) "
        "VALUES (:id,:t,:u,:d,:da,:pw,now(),false,true,false,0,:b,'ar')"),
        {"id": uid, "t": tenant_id, "u": uname, "d": display, "da": display_ar, "pw": pw_hash, "b": branch})
    for r in roles:
        conn.execute(text("INSERT INTO user_roles (id, tenant_id, user_id, role, scope, active) VALUES (:id,:t,:u,:r,'{}',true)"),
                     {"id": uuid.uuid4(), "t": tenant_id, "u": uid, "r": r.value})


def cmd_bootstrap(args) -> None:
    pw_hash = hash_password(_password())
    with get_owner_engine().begin() as conn:
        plat = create_tenant(conn, "PLATFORM", "RASD Platform Operations", "عمليات منصة رصد", synthetic=False, platform=True,
                             institution_type="platform")
        create_user(conn, plat, "ops", "Platform Operator", "مشغل المنصة", [Role.PLATFORM_OPERATOR], None, pw_hash)
        demo = create_tenant(conn, "SYNBANK", "Synthetic Demo Bank (simulation)", "البنك التجريبي (محاكاة)", synthetic=True)
        for u in DEMO_USERS:
            create_user(conn, demo, *u, pw_hash)
        ex = create_tenant(conn, "SYNEXCH", "Synthetic Exchange House (simulation)", "دار الصرافة التجريبية (محاكاة)",
                           synthetic=True, institution_type="exchange_house")
        for u in DEMO_USERS[:6]:
            create_user(conn, ex, *u, pw_hash, prefix="ex_")
    print(json.dumps({"tenants": {"PLATFORM": str(plat), "SYNBANK": str(demo), "SYNEXCH": str(ex)},
                      "users": ["ops"] + [u[0] for u in DEMO_USERS] + ["ex_" + u[0] for u in DEMO_USERS[:6]],
                      "password": "value of RASD_BOOTSTRAP_PASSWORD"}, indent=2))


def _tenant(code: str) -> uuid.UUID:
    with get_owner_engine().connect() as conn:
        row = conn.execute(text("SELECT id FROM tenants WHERE code = :c"), {"c": code}).first()
    if not row:
        sys.exit(f"Unknown tenant {code}")
    return row[0]


def cmd_generate(args) -> None:
    from rasd.simulation.generator import load

    tid = _tenant(args.tenant)
    stats = load(tid, seed=args.seed, n_customers=args.customers, as_of=date.fromisoformat(args.as_of))
    stats.pop("scenarios", None)
    print(json.dumps(stats, indent=2, default=str))


def cmd_analyze(args) -> None:
    """Run identity resolution and full analysis inline (or enqueue with --enqueue)."""
    from rasd.services.analysis import run_analysis
    from rasd.services.identity_resolution import resolve
    from rasd.services.jobs import enqueue
    from rasd.services.policy import active_policy, merged_config

    tid = _tenant(args.tenant)
    db = new_session(tid)
    try:
        if args.enqueue:
            jid = enqueue(db, tid, "analysis.run", {"trigger": "batch"}, priority=50)
            db.commit()
            print(json.dumps({"job_id": str(jid)}))
            return
        t0 = datetime.now(UTC)
        r = resolve(db, tid, None, merged_config(active_policy(db, tid).config))
        db.commit()
        print("identity resolution:", json.dumps(r), flush=True)
        out = run_analysis(db, tid, None, trigger="batch", progress=lambda **kw: print("progress", kw, flush=True)
                           if kw["done"] % 5000 == 0 or kw["done"] == kw["total"] else None)
        db.commit()
        out["wall_seconds"] = round((datetime.now(UTC) - t0).total_seconds(), 1)
        print(json.dumps(out, indent=2))
    finally:
        db.close()


def cmd_benchmark(args) -> None:
    from rasd.models import SimulationRun
    from rasd.services.policy import ENGINE_VERSION, active_policy
    from rasd.simulation.benchmark import run_benchmark

    tid = _tenant(args.tenant)
    db = new_session(tid)
    try:
        tenant_settings = db.execute(text("SELECT settings FROM tenants WHERE id = :t"), {"t": tid}).scalar()
        ds = tenant_settings.get("dataset", {})
        sim = SimulationRun(tenant_id=tid, dataset_version=ds.get("version", "unknown"), seed=ds.get("seed", 0),
                            engine_version=ENGINE_VERSION, policy_version=active_policy(db, tid).version, split=args.split,
                            status="running", started_at=datetime.now(UTC), params={"source": "cli"})
        db.add(sim)
        db.commit()
        out = run_benchmark(db, sim)
        sim.status = "completed"
        sim.finished_at = datetime.now(UTC)
        db.commit()
        print(json.dumps({"simulation_run_id": str(sim.id), **out}, indent=2, default=str))
    finally:
        db.close()


def _principal_for(db, username: str):
    """Build a Principal for a seeded user so the demo exercises the real service rules."""
    from sqlalchemy import select

    from rasd.api.common import Principal
    from rasd.models import Tenant, User, UserRole
    from rasd.security.rbac import permissions_for

    user = db.scalar(select(User).where(User.username == username))
    if user is None:
        sys.exit(f"Unknown user {username}; run bootstrap first")
    tenant = db.get(Tenant, user.tenant_id)
    roles = list(db.scalars(select(UserRole.role).where(UserRole.user_id == user.id, UserRole.active.is_(True))))
    return Principal(
        user_id=user.id, tenant_id=tenant.id, username=user.username, display_name=user.display_name,
        roles=roles, permissions=permissions_for(roles), session_id=uuid.uuid4(),
        tenant_is_synthetic=tenant.is_synthetic, tenant_is_platform=tenant.is_platform, tenant_name=tenant.name,
        branch_code=user.branch_code, mfa_enabled=user.mfa_enabled, mfa_passed=True,
        must_change_password=False, locale=user.locale,
    )


def cmd_demo(args) -> None:
    """Move a handful of cases through the real workflow so the demo tenant is not empty.

    Everything here goes through the same services the API uses, so separation of duties,
    assignment rules and the audit trail all apply.
    """
    from sqlalchemy import select

    from rasd.models import Case, Customer, VerificationRequest, VerificationResponse
    from rasd.services import cases as case_svc
    from rasd.services import reports as report_svc
    from rasd.services import verification as vr_svc

    tid = _tenant(args.tenant)
    db = new_session(tid)
    out = {"assigned": 0, "under_review": 0, "verification_requested": 0, "branch_responded": 0,
           "verification_accepted": 0, "reports_drafted": 0, "proposed_closure": 0}
    try:
        p_senior = _principal_for(db, args.prefix + "senior1")
        analysts = [_principal_for(db, args.prefix + n) for n in ("analyst1", "analyst2")]
        # Only two branch officers exist in the seeded tenant, so demo requests rotate between them
        # regardless of which of the thirty branches the customer belongs to.
        branches = [_principal_for(db, args.prefix + n) for n in ("branch1", "branch2")]
        answered = requested = 0
        cases = list(db.scalars(select(Case).where(Case.tenant_id == tid, Case.status == "new")
                                .order_by(Case.sla_due_at).limit(args.count)))
        if not cases:
            sys.exit("No new cases found; run `analyze` first")
        for i, case in enumerate(cases):
            analyst = analysts[i % len(analysts)]
            case_svc.transition(db, p_senior, case, "assign", expected_version=case.lock_version,
                                reason="إسناد ضمن تهيئة العرض التجريبي. Assigned during demo seeding.", payload={"assignee_id": str(analyst.user_id)})
            out["assigned"] += 1
            db.commit()
            if i % 4 == 0:
                continue  # leave some cases sitting in the queue, as they would be in real life
            case_svc.transition(db, analyst, case, "start_review", expected_version=case.lock_version,
                                reason=None, payload={})
            out["under_review"] += 1
            db.commit()
            customer = db.get(Customer, case.customer_id)
            if i % 3 == 0:
                requested += 1
                officer = branches[requested % len(branches)]
                vr = vr_svc.create_request(
                    db, analyst, customer_id=customer.id, case_id=case.id,
                    fields=["source_of_funds"], documents=[], reason_code="kyc_refresh",
                    instructions="يرجى تأكيد مصدر أموال العميل مع ذكر المستند الداعم. "
                                 "Please confirm the customer's source of funds and note the supporting document.",
                    due_days=5, quality_issue_ids=[], recipient_id=officer.user_id)
                out["verification_requested"] += 1
                db.commit()
                if requested % 3 == 0:  # some requests already answered by the branch
                    resp = vr_svc.submit_response(
                        db, officer, vr,
                        field_values={"source_of_funds": "salary"}, unavailable={},
                        explanation="تم التأكيد مع العميل في الفرع والاطلاع على كشف الراتب. "
                                    "Confirmed with the customer in branch; payslip seen.", document_ids=[])
                    out["branch_responded"] += 1
                    db.commit()
                    answered += 1
                    if answered % 3 == 1:  # and one of those already reviewed and accepted
                        # The case owner reviews: they are not the responder (the branch officer is),
                        # so separation of duties holds, and they can see the case.
                        vr_svc.review_response(db, analyst, resp, decision="accept",
                                               reason="مطابق لكشف الراتب المحفوظ؛ تم تحديث الملف. "
                                                      "Matches the payslip on file; the profile was updated.")
                        out["verification_accepted"] += 1
                        db.commit()
                continue
            if i % 5 == 0:
                report_svc.create_draft(db, analyst, case, "internal_summary")
                out["reports_drafted"] += 1
                db.commit()
            if i % 7 == 0:
                case_svc.transition(db, analyst, case, "propose_closure", expected_version=case.lock_version,
                                    reason="النشاط متوافق مع الملف المُصرّح به للعميل. "
                                           "Activity is consistent with the customer's declared profile.",
                                    payload={"outcome": "no_further_action"})
                out["proposed_closure"] += 1
                db.commit()
        pending = db.scalar(select(func.count()).select_from(VerificationRequest)
                            .where(VerificationRequest.tenant_id == tid, VerificationRequest.status == "open"))
        responses = db.scalar(select(func.count()).select_from(VerificationResponse)
                              .where(VerificationResponse.tenant_id == tid, VerificationResponse.review_status == "pending"))
        out["branch_inbox_open"] = pending
        out["awaiting_analyst_review"] = responses
    finally:
        db.close()
    print(json.dumps(out, indent=2))


def cmd_worker(args) -> None:
    from rasd.services.jobs import run_worker

    run_worker()


def cmd_drain(args) -> None:
    from rasd.services import register_handlers
    from rasd.services.jobs import drain

    register_handlers()
    print(json.dumps({"jobs_processed": drain()}))


def cmd_migrate(args) -> None:
    from alembic import command
    from alembic.config import Config

    here = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    cfg = Config(os.path.join(here, "alembic.ini"))
    cfg.set_main_option("script_location", os.path.join(here, "migrations"))
    command.upgrade(cfg, "head")
    print("migrations applied")


def main(argv: list[str] | None = None) -> None:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s %(message)s")
    get_settings()
    ap = argparse.ArgumentParser(prog="rasd")
    sub = ap.add_subparsers(dest="cmd", required=True)
    sub.add_parser("migrate").set_defaults(fn=cmd_migrate)
    sub.add_parser("bootstrap").set_defaults(fn=cmd_bootstrap)
    g = sub.add_parser("generate")
    g.add_argument("--tenant", default="SYNBANK")
    g.add_argument("--seed", type=int, default=20261212)
    g.add_argument("--customers", type=int, default=50_000)
    g.add_argument("--as-of", default="2026-12-01")
    g.set_defaults(fn=cmd_generate)
    a = sub.add_parser("analyze")
    a.add_argument("--tenant", default="SYNBANK")
    a.add_argument("--enqueue", action="store_true")
    a.set_defaults(fn=cmd_analyze)
    b = sub.add_parser("benchmark")
    b.add_argument("--tenant", default="SYNBANK")
    b.add_argument("--split", default="test", choices=["train", "validation", "test", "all"])
    b.set_defaults(fn=cmd_benchmark)
    d = sub.add_parser("demo", help="move some cases through the workflow so the demo is not empty")
    d.add_argument("--tenant", default="SYNBANK")
    d.add_argument("--count", type=int, default=40)
    d.add_argument("--prefix", default="", help="username prefix, for test tenants")
    d.set_defaults(fn=cmd_demo)
    sub.add_parser("worker").set_defaults(fn=cmd_worker)
    sub.add_parser("drain").set_defaults(fn=cmd_drain)
    args = ap.parse_args(argv)
    args.fn(args)


if __name__ == "__main__":
    main()
