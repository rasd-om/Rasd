"""End-to-end workflow tests: case lifecycle with branch verification and reanalysis, separation of
duties, optimistic concurrency, reports, policy governance, ingestion idempotency and documents."""

from __future__ import annotations

import io
import time

from tests.conftest import drain_jobs, needs_db

pytestmark = needs_db


def _user_id(api, username):
    return next(u["id"] for u in api.get("/users").json() if u["username"] == username)


def test_dashboard_reflects_database(login, world):
    d = login(world.u("manager1")).get("/dashboard").json()
    assert d["customers"] == 1200
    assert sum(d["routes"].values()) == 1200
    assert d["is_synthetic"] is True


def test_case_lifecycle_with_branch_verification(login, world):
    manager = login(world.u("manager1"))
    analyst = login(world.u("analyst1"))
    other_analyst = login(world.u("analyst2"))
    branch = login(world.u("branch1"))
    admin = login(world.u("admin"))
    analyst_id = _user_id(admin, world.u("analyst1"))
    branch_id = _user_id(admin, world.u("branch1"))

    case = manager.get("/cases?status=new&limit=1").json()["items"][0]
    cid = case["id"]
    # assign
    r = manager.post(f"/cases/{cid}/transitions", json={"action": "assign", "assignee_id": analyst_id,
                                                        "reason": "assign for review", "expected_version": case["lock_version"]})
    assert r.status_code == 200, r.text
    v = r.json()["lock_version"]
    # stale version is rejected
    stale = manager.post(f"/cases/{cid}/transitions", json={"action": "assign", "assignee_id": analyst_id,
                                                            "reason": "again", "expected_version": v - 1})
    assert stale.status_code == 409
    # another analyst cannot see it
    assert other_analyst.get(f"/cases/{cid}").status_code == 404
    detail = analyst.get(f"/cases/{cid}").json()
    assert "start_review" in detail["allowed_actions"]
    assert detail["agent_results"], "case must show agent evidence"
    r = analyst.post(f"/cases/{cid}/transitions", json={"action": "start_review", "expected_version": v})
    assert r.status_code == 200
    v = r.json()["lock_version"]

    # request branch verification
    customer_id = detail["customer"]["id"]
    vr = analyst.post("/verification-requests", json={
        "customer_id": customer_id, "case_id": cid, "fields": ["source_of_funds"], "documents": [],
        "reason_code": "kyc_refresh", "instructions": "Please confirm the source of funds", "recipient_id": branch_id,
    }, headers={"Idempotency-Key": f"vr-{cid}"})
    assert vr.status_code == 201, vr.text
    # idempotent replay returns the same request
    again = analyst.post("/verification-requests", json={
        "customer_id": customer_id, "case_id": cid, "fields": ["source_of_funds"], "documents": [],
        "reason_code": "kyc_refresh", "instructions": "Please confirm the source of funds", "recipient_id": branch_id,
    }, headers={"Idempotency-Key": f"vr-{cid}"})
    assert again.json()["id"] == vr.json()["id"]
    vrid = vr.json()["id"]
    assert analyst.get(f"/cases/{cid}").json()["case"]["status"] == "awaiting_verification"

    # branch sees minimal information only
    inbox = branch.get("/branch/inbox").json()
    item = next(i for i in inbox if i["id"] == vrid)
    assert set(item) == {"id", "reference", "status", "due_at", "customer", "requested_fields", "requested_documents",
                         "instructions", "reason_code", "overdue"}
    assert set(item["customer"]) == {"external_id", "display_name", "display_name_ar", "branch_code"}
    # branch may only answer requested fields
    bad = branch.post(f"/branch/requests/{vrid}/respond", json={"field_values": {"occupation": "x"}})
    assert bad.status_code == 422
    ok = branch.post(f"/branch/requests/{vrid}/respond", json={"field_values": {"source_of_funds": "salary"},
                                                                "explanation": "Confirmed with customer in branch"})
    assert ok.status_code == 201, ok.text

    # analyst accepts; case moves to reanalysis and the worker brings it back
    req = analyst.get(f"/verification-requests/{vrid}").json()
    rid = req["responses"][0]["id"]
    r = analyst.post(f"/verification-responses/{rid}/review", json={"decision": "accept", "reason": "matches documents on file"})
    assert r.status_code == 200, r.text
    assert analyst.get(f"/cases/{cid}").json()["case"]["status"] == "reanalysis"
    drain_jobs()
    detail = analyst.get(f"/cases/{cid}").json()
    assert detail["case"]["status"] == "under_review"
    assert any(e["event_type"] == "reanalysis_complete" for e in detail["events"])
    v = detail["case"]["lock_version"]

    # propose closure; analyst cannot approve; manager can
    r = analyst.post(f"/cases/{cid}/transitions", json={"action": "propose_closure", "outcome": "no_further_action",
                                                        "reason": "activity explained by verified income", "expected_version": v})
    assert r.status_code == 200, r.text
    v = r.json()["lock_version"]
    denied = analyst.post(f"/cases/{cid}/transitions", json={"action": "approve_closure", "reason": "self", "expected_version": v})
    assert denied.status_code == 403
    r = manager.post(f"/cases/{cid}/transitions", json={"action": "approve_closure", "reason": "agree with analyst",
                                                        "expected_version": v})
    assert r.status_code == 200, r.text
    assert r.json()["status"] == "closed"

    # the full trail is in the audit log
    auditor = login(world.u("auditor1"), fresh=True)
    actions = {e["action"] for e in auditor.get(f"/audit?resource_id={cid}&limit=200").json()["items"]}
    assert {"case.assign", "case.start_review", "case.propose_closure", "case.approve_closure"} <= actions


def test_committee_requires_quorum_and_assigned_members(login, world):
    manager = login(world.u("manager1"))
    manager2 = login(world.u("manager2"))
    senior = login(world.u("analyst2"))
    admin = login(world.u("admin"))
    analyst2_id = _user_id(admin, world.u("analyst2"))
    c1, c2, c3 = (_user_id(admin, world.u(f"committee{i}")) for i in (1, 2, 3))
    case = manager.get("/cases?status=new&limit=1").json()["items"][0]
    cid = case["id"]
    v = manager.post(f"/cases/{cid}/transitions", json={"action": "assign", "assignee_id": analyst2_id, "reason": "assign",
                                                        "expected_version": case["lock_version"]}).json()["lock_version"]
    v = senior.post(f"/cases/{cid}/transitions", json={"action": "start_review", "expected_version": v}).json()["lock_version"]
    v = senior.post(f"/cases/{cid}/transitions", json={"action": "propose_closure", "outcome": "escalated",
                                                       "reason": "needs committee", "expected_version": v}).json()["lock_version"]
    r = manager.post(f"/cases/{cid}/transitions", json={"action": "escalate_to_committee", "committee_member_ids": [c1, c2],
                                                        "reason": "material case", "expected_version": v})
    assert r.status_code == 200, r.text
    v = r.json()["lock_version"]
    # quorum not met
    r = manager2.post(f"/cases/{cid}/transitions", json={"action": "finalize_committee", "reason": "finalize", "expected_version": v})
    assert r.status_code == 409 and r.json()["error"]["code"] == "quorum_not_met"
    # an unassigned committee member cannot vote
    assert c3
    outsider = login(world.u("committee3"))
    assert outsider.post(f"/cases/{cid}/committee-decisions", json={"decision": "escalated", "reason": "outsider vote"}).status_code == 404
    for name in ("committee1", "committee2"):
        m = login(world.u(name))
        assert any(x["id"] == cid for x in m.get("/committee/queue").json())
        assert m.post(f"/cases/{cid}/committee-decisions", json={"decision": "escalated", "reason": "agree escalate"}).status_code == 201
    r = manager2.post(f"/cases/{cid}/transitions", json={"action": "finalize_committee", "reason": "committee agreed",
                                                         "expected_version": v})
    assert r.status_code == 200, r.text


def test_report_draft_approval_and_export(login, world):
    manager = login(world.u("manager1"))
    manager2 = login(world.u("manager2"))
    analyst = login(world.u("analyst1"))
    admin = login(world.u("admin"))
    case = manager.get("/cases?status=new&limit=1").json()["items"][0]
    manager.post(f"/cases/{case['id']}/transitions", json={"action": "assign", "assignee_id": _user_id(admin, world.u("analyst1")),
                                                           "reason": "assign for report", "expected_version": case["lock_version"]})
    # managers approve reports but do not draft them
    assert manager.post("/reports", json={"case_id": case["id"], "kind": "str_draft"}).status_code == 403
    r = analyst.post("/reports", json={"case_id": case["id"], "kind": "str_draft"})
    assert r.status_code == 201, r.text
    rid = r.json()["id"]
    rep = analyst.get(f"/reports/{rid}").json()
    assert "DRAFT" in rep["version"]["content"]["kind_notice"]
    assert rep["report"]["submitted_externally"] is False
    assert analyst.put(f"/reports/{rid}/narrative", json={"narrative": "Analyst narrative", "expected_version": 1}).status_code == 200
    assert analyst.put(f"/reports/{rid}/narrative", json={"narrative": "stale", "expected_version": 1}).status_code == 409
    assert analyst.post(f"/reports/{rid}/submit").status_code == 200
    assert analyst.post(f"/reports/{rid}/decision", json={"decision": "approved", "reason": "self approval"}).status_code == 403
    # export before approval is refused
    assert manager.post(f"/reports/{rid}/export", json={"format": "json", "reason": "too early"}).status_code == 409
    assert manager2.post(f"/reports/{rid}/decision", json={"decision": "approved", "reason": "reviewed evidence"}).status_code == 200
    ex = manager.post(f"/reports/{rid}/export", json={"format": "md", "reason": "internal committee pack"})
    assert ex.status_code == 200
    assert b"not submitted" in ex.content.lower()


def test_policy_change_requires_replay_and_second_person(login, world):
    manager = login(world.u("manager1"))
    manager2 = login(world.u("manager2"))
    r = manager.post("/policies", json={"config": {"fusion": {"review_threshold": 60}},
                                        "change_reason": "tighten review threshold for test"})
    assert r.status_code == 201, r.text
    pid = r.json()["id"]
    bad = manager.post("/policies", json={"config": {"fusion": {"review_threshold": 10}}, "change_reason": "invalid ordering test"})
    assert bad.status_code == 422
    assert manager.post(f"/policies/{pid}/actions", json={"action": "submit", "reason": "ready"}).status_code == 409
    drain_jobs()
    detail = manager.get(f"/policies/{pid}").json()
    assert detail["policy"]["replay_result"]["sample"] > 0
    assert manager.post(f"/policies/{pid}/actions", json={"action": "submit", "reason": "replay reviewed"}).status_code == 200
    assert manager.post(f"/policies/{pid}/actions", json={"action": "approve", "reason": "approving my own change"}).status_code == 403
    assert manager2.post(f"/policies/{pid}/actions", json={"action": "approve", "reason": "reviewed replay"}).status_code == 200
    assert manager2.post(f"/policies/{pid}/actions", json={"action": "reject", "reason": "too late"}).status_code == 409


def test_ingestion_is_idempotent_and_validates(login, world):
    manager = login(world.u("manager1"))
    sources = manager.get("/sources").json()
    src = next(s for s in sources if s["authorized"])
    csv = ("external_id,account_external_id,booked_at,amount,currency,direction,channel\n"
           f"NEW-{world.suffix}-1,UNKNOWN-ACCOUNT,2026-11-20T10:00:00Z,150.000,OMR,credit,transfer\n"
           f"NEW-{world.suffix}-2,UNKNOWN-ACCOUNT,2026-11-20T10:00:00,150.000,OMR,credit,transfer\n").encode()

    def upload():
        return manager.post("/ingestion/batches", files={"file": ("txns.csv", io.BytesIO(csv), "text/csv")},
                            data={"source_id": src["id"], "kind": "transactions", "mapping": "{}"})

    r1 = upload()
    assert r1.status_code == 202, r1.text
    r2 = upload()
    assert r2.json()["batch_id"] == r1.json()["batch_id"] and r2.json()["duplicate_of_existing"] is True
    drain_jobs()
    b = manager.get(f"/ingestion/batches/{r1.json()['batch_id']}").json()
    assert b["batch"]["status"] == "validated"
    assert b["batch"]["rows_total"] == 2
    assert b["batch"]["rows_rejected"] == 2  # unknown account + missing timezone
    assert manager.post(f"/ingestion/batches/{r1.json()['batch_id']}/commit").status_code == 409


def test_upload_rejects_disguised_files(login, world):
    analyst = login(world.u("analyst1"))
    cases = analyst.get("/cases?limit=1").json()["items"]
    if not cases:
        return
    r = analyst.post("/documents", files={"file": ("invoice.pdf", io.BytesIO(b"MZ\x90\x00 not a pdf"), "application/pdf")},
                     data={"purpose": "case", "case_id": cases[0]["id"]})
    assert r.status_code == 422 and r.json()["error"]["code"] == "file_signature_mismatch"
    ok = analyst.post("/documents", files={"file": ("note.txt", io.BytesIO("ملاحظة نصية".encode()), "text/plain")},
                      data={"purpose": "case", "case_id": cases[0]["id"]})
    assert ok.status_code == 201, ok.text
    did = ok.json()["id"]
    assert analyst.get(f"/documents/{did}/content").status_code == 200
    branch = login(world.u("branch2"))
    assert branch.get(f"/documents/{did}/content").status_code == 404


def test_identity_decision_never_merges_and_requeues(login, world):
    analyst = login(world.u("analyst1"))
    cands = analyst.get("/identity-candidates?status=open&limit=5").json()
    if not cands["items"]:
        return
    c = next((x for x in cands["items"] if x["match_kind"] != "screening"), None)
    if c is None:
        return
    r = analyst.post(f"/identity-candidates/{c['id']}/decide", json={"decision": "different_entities", "reason": "different dates of birth"})
    assert r.status_code == 200
    assert analyst.post(f"/identity-candidates/{c['id']}/decide", json={"decision": "same_entity", "reason": "again"}).status_code == 409
    t0 = time.time()
    drain_jobs()
    assert time.time() - t0 < 120


def test_relationship_graph_renders_for_customers_with_ownership_links(login, world):
    """Regression: ownership-link confidence is a label ('high'), and the graph once tried float() on it."""
    from sqlalchemy import text

    from rasd.db import new_session

    s = new_session(world.tenant_a)
    try:
        ids = [r[0] for r in s.execute(text(
            "SELECT DISTINCT c.id FROM customers c JOIN entity_links l "
            "ON l.src_entity_id = c.entity_id OR l.dst_entity_id = c.entity_id "
            "WHERE l.confidence IS NOT NULL ORDER BY c.id LIMIT 25")).all()]
    finally:
        s.close()
    assert ids, "the synthetic population should contain ownership links"
    api = login(world.u("manager1"))
    for cid in ids:
        r = api.get(f"/customers/{cid}/graph")
        assert r.status_code == 200, r.text
        # a customer may only be a director, so accept any entity-link kind
        assert any(e["kind"] in ("owns", "controls", "director_of") for e in r.json()["edges"])


def test_paging_through_a_tied_sort_never_repeats_or_skips(login, world):
    """Regression: sorting by score has many ties (unscored customers are all 0). Without a tie-breaker
    the database may order ties differently per page, so paging repeated some rows and skipped others."""
    api = login(world.u("manager1"))
    seen: list[str] = []
    cursor = None
    while True:
        q = "/customers?sort=-score&limit=50" + (f"&cursor={cursor}" if cursor else "")
        page = api.get(q).json()
        seen.extend(c["id"] for c in page["items"])
        cursor = page["next_cursor"]
        if not cursor:
            break
    assert len(seen) == page["total"]
    assert len(set(seen)) == len(seen), f"{len(seen) - len(set(seen))} rows repeated across pages"


def test_status_all_returns_every_status(login, world):
    """Regression: the 'All' status filter sent an empty value, which the browser drops, so the API
    fell back to its default ('open') and 'All' silently meant 'open only'."""
    manager = login(world.u("manager1"))
    # analyst1, not senior1: the MFA test enrols senior1, so a later password-only login cannot read data
    analyst = login(world.u("analyst1"))
    for api, path in ((manager, "/alerts"), (analyst, "/identity-candidates"), (manager, "/quality/issues")):
        default = api.get(f"{path}?limit=1").json()["total"]
        everything = api.get(f"{path}?status=all&limit=1").json()["total"]
        assert everything >= default, path
    # the population has dismissed/in-case alerts and closed issues by now, so 'all' must exceed 'open'
    assert manager.get("/alerts?status=all&limit=1").json()["total"] > manager.get("/alerts?limit=1").json()["total"]
