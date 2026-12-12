"""Record a browser-demo snapshot by calling the real API.

Every response in the snapshot comes from the running application over a synthetic tenant, so the
static demo on GitHub Pages shows genuine engine output rather than hand-written fixtures.

    python scripts/export_demo.py --out ../frontend/src/demo/snapshot.json [--simulation-db URL]

The RASD_* environment variables select the database to read (use a dedicated demo database).
"""

from __future__ import annotations

import argparse
import json
import os
import sys
from datetime import UTC, datetime

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from fastapi.testclient import TestClient  # noqa: E402

DEMO_USERS = ["admin", "analyst1", "analyst2", "senior1", "manager1", "manager2", "committee1", "committee2",
              "committee3", "branch1", "branch2", "auditor1", "simop1"]

# Transaction fields the interface actually shows; dropping the rest keeps the page light.
TX_FIELDS = ("id", "booked_at", "direction", "amount", "currency", "amount_base", "channel", "counterparty_name",
             "description", "reversal_of")


class Recorder:
    def __init__(self, app, password: str):
        self.app = app
        self.password = password
        self.clients: dict[str, TestClient] = {}

    def as_user(self, username: str) -> TestClient:
        if username not in self.clients:
            c = TestClient(self.app)
            r = c.post("/api/v1/auth/login", json={"username": username, "password": self.password})
            r.raise_for_status()
            self.clients[username] = c
        return self.clients[username]

    def get(self, username: str, path: str):
        r = self.as_user(username).get(f"/api/v1{path}")
        if r.status_code != 200:
            raise RuntimeError(f"{username} GET {path} -> {r.status_code}: {r.text[:200]}")
        return r.json()

    def post(self, username: str, path: str, body):
        c = self.as_user(username)
        r = c.post(f"/api/v1{path}", json=body, headers={"X-CSRF-Token": c.cookies.get("rasd_csrf") or ""})
        if r.status_code != 200:
            raise RuntimeError(f"{username} POST {path} -> {r.status_code}: {r.text[:200]}")
        return r.json()

    def all_pages(self, username: str, path: str, params: str = "", cap: int | None = None) -> list:
        items: list = []
        cursor = None
        while True:
            q = f"{path}?{params}" if params else path
            q += f"{'&' if '?' in q else '?'}limit=200" + (f"&cursor={cursor}" if cursor else "")
            page = self.get(username, q)
            items.extend(page["items"])
            cursor = page.get("next_cursor")
            if not cursor or (cap and len(items) >= cap):
                break
        return items[:cap] if cap else items


def record(out: str, simulation_db: str | None) -> dict:
    from rasd.main import create_app

    rec = Recorder(create_app(), os.environ["RASD_BOOTSTRAP_PASSWORD"])
    M = "manager1"  # sees every case; per-user visibility is re-applied by the browser demo

    snap: dict = {"meta": {"captured_at": datetime.now(UTC).isoformat()}}
    snap["me"] = {u: rec.get(u, "/auth/me") for u in DEMO_USERS}
    snap["users"] = rec.get("admin", "/users")
    snap["roles"] = rec.get("admin", "/roles")
    snap["tenant"] = rec.get(M, "/tenant")
    dash = rec.get(M, "/dashboard")
    snap["meta"].update(analysis_as_of=dash.get("analysis_as_of"), dataset=dash.get("dataset"))

    # ---- lists (complete; the demo filters, sorts and pages them in the browser)
    snap["customers"] = rec.all_pages(M, "/customers", "sort=-score")
    snap["alerts"] = rec.all_pages(M, "/alerts", "status=")
    snap["cases"] = rec.all_pages(M, "/cases", "open_only=false")
    snap["identity_candidates"] = rec.all_pages("senior1", "/identity-candidates", "status=")
    snap["trade_records"] = rec.all_pages(M, "/trade-records")
    snap["asset_events"] = rec.all_pages(M, "/digital-asset-events")
    snap["quality_issues"] = rec.all_pages(M, "/quality/issues", "status=")
    snap["quality_summary"] = rec.get(M, "/quality/summary")
    snap["behavior_snapshots"] = rec.all_pages(M, "/behavior-snapshots", "status=")
    snap["reports"] = rec.all_pages(M, "/reports")
    snap["verification_requests"] = rec.all_pages(M, "/verification-requests")
    snap["audit"] = rec.all_pages("auditor1", "/audit", "sort=-id", cap=1500)
    snap["sources"] = rec.get(M, "/sources")
    snap["ingestion_schemas"] = rec.get(M, "/ingestion/schemas")
    snap["ingestion_batches"] = rec.all_pages(M, "/ingestion/batches")
    snap["verification_options"] = rec.get("analyst1", "/verification/options")
    snap["policies"] = rec.get(M, "/policies")
    snap["policy_details"] = {p["id"]: rec.get(M, f"/policies/{p['id']}") for p in snap["policies"]["items"]}
    snap["system_health"] = rec.get("admin", "/system/health")
    snap["jobs"] = rec.all_pages("admin", "/jobs", cap=100)
    snap["assignable"] = {r: rec.get(M, f"/assignable-users?role={r}") for r in
                          ("analyst", "committee_member", "branch_officer")}
    snap["notifications"] = {u: rec.get(u, "/notifications") for u in DEMO_USERS}

    # ---- per-customer detail
    details, behavior, graph, trade, assets, profiles, txs = {}, {}, {}, {}, {}, {}, {}
    for i, c in enumerate(snap["customers"]):
        cid = c["id"]
        details[cid] = rec.get(M, f"/customers/{cid}")
        behavior[cid] = rec.get(M, f"/customers/{cid}/behavior")
        graph[cid] = rec.get(M, f"/customers/{cid}/graph")
        trade[cid] = rec.get(M, f"/customers/{cid}/trade")
        assets[cid] = rec.get(M, f"/customers/{cid}/assets")
        profiles[cid] = rec.get(M, f"/customers/{cid}/profile-versions")
        txs[cid] = [{k: t.get(k) for k in TX_FIELDS} for t in rec.all_pages(M, f"/customers/{cid}/transactions")]
        if i % 200 == 0:
            print(f"  customers {i}/{len(snap['customers'])}", flush=True)
    snap["customer_details"], snap["behavior"], snap["graph"] = details, behavior, graph
    snap["customer_trade"], snap["customer_assets"], snap["profile_versions"], snap["transactions"] = trade, assets, profiles, txs

    snap["case_details"] = {c["id"]: rec.get(M, f"/cases/{c['id']}") for c in snap["cases"]}
    snap["report_details"] = {r["id"]: rec.get(M, f"/reports/{r['id']}") for r in snap["reports"]}
    snap["verification_details"] = {v["id"]: rec.get(M, f"/verification-requests/{v['id']}")
                                    for v in snap["verification_requests"]}
    snap["branch_inbox"] = {u: rec.get(u, "/branch/inbox?status=all") for u in ("branch1", "branch2")}

    # ---- every evidence record the interface can link to
    ev_ids: set[str] = set()
    for d in list(details.values()) + list(snap["case_details"].values()):
        for a in d.get("agent_results") or []:
            ev_ids.update(a.get("evidence_ids") or [])
            ev_ids.update(a.get("counterevidence_ids") or [])
    for b in behavior.values():
        a = b.get("agent_result") or {}
        ev_ids.update(a.get("evidence_ids") or [])
        ev_ids.update(a.get("counterevidence_ids") or [])
    for r in snap["report_details"].values():
        ev_ids.update(r["version"].get("evidence_refs") or [])
    evidence: dict = {}
    ids = sorted(ev_ids)
    for i in range(0, len(ids), 200):
        for e in rec.post(M, "/evidence/batch", ids[i : i + 200]):
            evidence[e["id"]] = e
    snap["evidence"] = evidence

    # ---- the benchmark from the full 50,000-customer run (a separate database)
    snap["simulation"] = {"runs": [], "details": {}}
    if simulation_db:
        snap["simulation"] = record_simulation(simulation_db)

    snap["meta"]["customers"] = len(snap["customers"])
    write_split(snap, out)
    return {k: (len(v) if isinstance(v, list | dict) else v) for k, v in snap.items() if k != "meta"} | {"meta": snap["meta"]}


PER_CUSTOMER = ("customer_details", "behavior", "graph", "customer_trade", "customer_assets", "profile_versions",
                "transactions")


def write_split(snap: dict, out_dir: str) -> None:
    """A small core file loaded once, plus 16 gzipped shards of per-customer detail fetched when a
    customer is opened. Keeps the first page load light; shards are keyed by the id's first hex digit."""
    import gzip

    os.makedirs(out_dir, exist_ok=True)
    for f in os.listdir(out_dir):
        if f.endswith(".json.gz"):
            os.remove(os.path.join(out_dir, f))
    shards: dict[str, dict] = {}
    for key in PER_CUSTOMER:
        for cid, value in snap.pop(key).items():
            shards.setdefault(cid[0], {}).setdefault(cid, {})[key] = value
    core = json.dumps(snap, ensure_ascii=False, separators=(",", ":")).encode()
    with gzip.open(os.path.join(out_dir, "core.json.gz"), "wb", compresslevel=9) as f:
        f.write(core)
    for prefix, data in shards.items():
        with gzip.open(os.path.join(out_dir, f"customers-{prefix}.json.gz"), "wb", compresslevel=9) as f:
            f.write(json.dumps(data, ensure_ascii=False, separators=(",", ":")).encode())


def record_simulation(db_url: str) -> dict:
    """Read the stored benchmark from another database without disturbing this process's engines."""
    import subprocess

    code = (
        "import json,os;from fastapi.testclient import TestClient;from rasd.main import create_app;"
        "c=TestClient(create_app());"
        "c.post('/api/v1/auth/login',json={'username':'simop1','password':os.environ['RASD_BOOTSTRAP_PASSWORD']}).raise_for_status();"
        "runs=c.get('/api/v1/simulation/runs').json();"
        "runs=[r for r in runs if r['status']=='completed'][:3];"
        "print(json.dumps({'runs':runs,'details':{r['id']:c.get('/api/v1/simulation/runs/'+r['id']).json() for r in runs}}))"
    )
    env = {**os.environ, "RASD_DATABASE_URL": db_url}
    # fixed program text; the database address travels in the environment, never on the command line
    res = subprocess.run([sys.executable, "-c", code], env=env, capture_output=True, text=True,  # noqa: S603
                         cwd=os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
    if res.returncode != 0:
        raise RuntimeError(res.stderr[-800:])
    return json.loads(res.stdout.strip().splitlines()[-1])


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", required=True, help="output directory, e.g. ../frontend/demo-data")
    ap.add_argument("--simulation-db", help="database URL holding the full benchmark run (optional)")
    a = ap.parse_args()
    summary = record(a.out, a.simulation_db)
    print(json.dumps(summary, indent=1, default=str))
    total = sum(os.path.getsize(os.path.join(a.out, f)) for f in os.listdir(a.out))
    print("files:", sorted(os.listdir(a.out))[:3], "...", "total compressed bytes:", total)
