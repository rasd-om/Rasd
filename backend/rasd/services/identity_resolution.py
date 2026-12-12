"""Identity candidate generation. Produces *candidates* for human review; never merges records.

* exact_identifier   - two customers share the same keyed hash of their registration number
                       and similar names (possible duplicate record)
* identifier_conflict- same identifier hash, clearly different names (verification needed)
* name_similarity    - individuals whose full cross-script name skeletons match closely
                       (blocking on first+last token keeps this tractable for 50,000 customers)
* screening          - similarity to an entry of a screening list (only SYNTHETIC lists exist here)
"""

from __future__ import annotations

import uuid
from collections import defaultdict

from sqlalchemy import text
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from rasd.agents.normalize import name_similarity, skeleton_tokens
from rasd.models import IdentityCandidate


def _block(tokens: list[str]) -> str | None:
    return f"{tokens[0]}|{tokens[-1]}" if len(tokens) >= 2 else None


def _load_people(db: Session, tenant_id: uuid.UUID, customer_ids: list[uuid.UUID] | None) -> list[dict]:
    sql = """SELECT c.id AS customer_id, c.entity_id, c.entity_type, p.name_en, p.name_ar, p.registration_number_hash
             FROM customers c JOIN customer_profiles p ON p.customer_id = c.id AND p.version = c.current_profile_version
               AND p.tenant_id = c.tenant_id
             WHERE c.tenant_id = :t AND c.entity_id IS NOT NULL"""
    params: dict = {"t": tenant_id}
    if customer_ids is not None:
        sql += " AND c.id = ANY(:ids)"
        params["ids"] = customer_ids
    return [dict(r) for r in db.execute(text(sql), params).mappings()]


def resolve(db: Session, tenant_id: uuid.UUID, customer_ids: list[uuid.UUID] | None = None, policy: dict | None = None) -> dict:
    pol = (policy or {}).get("identity", {})
    min_sim = pol.get("candidate_min_similarity", 0.92)
    min_screen = pol.get("screening_min_similarity", 0.9)
    subjects = _load_people(db, tenant_id, customer_ids)
    universe = subjects if customer_ids is None else None
    candidates: dict[tuple, dict] = {}

    def add(a: dict, b: dict, kind: str, score: float, fields: list, conflicts: list) -> None:
        ea, eb = sorted([a["entity_id"], b["entity_id"]], key=str)
        ca = a["customer_id"] if ea == a["entity_id"] else b["customer_id"]
        cb = b["customer_id"] if ca == a["customer_id"] else a["customer_id"]
        key = (ea, eb)
        prev = candidates.get(key)
        if prev and prev["score"] >= score:
            return
        candidates[key] = dict(
            id=uuid.uuid4(), tenant_id=tenant_id, entity_a_id=ea, entity_b_id=eb, customer_a_id=ca, customer_b_id=cb,
            match_kind=kind, score=round(score, 4),
            confidence="high" if kind == "exact_identifier" else ("medium" if score >= 0.97 else "low"),
            matched_fields=fields, conflicts=conflicts, status="pending",
        )

    # --- exact identifier hash
    if universe is not None:
        by_hash: dict[str, list[dict]] = defaultdict(list)
        for p in universe:
            if p["registration_number_hash"]:
                by_hash[p["registration_number_hash"]].append(p)
        groups = [g for g in by_hash.values() if len(g) > 1]
    else:
        hashes = [p["registration_number_hash"] for p in subjects if p["registration_number_hash"]]
        others = [dict(r) for r in db.execute(text(
            """SELECT c.id AS customer_id, c.entity_id, c.entity_type, p.name_en, p.name_ar, p.registration_number_hash
               FROM customers c JOIN customer_profiles p ON p.customer_id = c.id AND p.version = c.current_profile_version
                 AND p.tenant_id = c.tenant_id
               WHERE c.tenant_id = :t AND c.entity_id IS NOT NULL AND p.registration_number_hash = ANY(:h)"""),
            {"t": tenant_id, "h": hashes}).mappings()]
        by_hash = defaultdict(list)
        for p in others:
            by_hash[p["registration_number_hash"]].append(p)
        groups = [g for g in by_hash.values() if len(g) > 1]
    for g in groups:
        for i in range(len(g)):
            for j in range(i + 1, len(g)):
                a, b = g[i], g[j]
                if a["entity_id"] == b["entity_id"]:
                    continue
                sim = max(name_similarity(a["name_en"] or "", b["name_en"] or ""),
                          name_similarity(a["name_ar"] or "", b["name_ar"] or ""))
                if sim >= 0.8:
                    add(a, b, "exact_identifier", 0.99, [{"field": "registration_number", "match": "exact_hash"},
                                                         {"field": "name", "similarity": round(sim, 3)}], [])
                else:
                    add(a, b, "identifier_conflict", 0.9, [{"field": "registration_number", "match": "exact_hash"}],
                        [{"field": "name", "similarity": round(sim, 3), "a": a["name_en"], "b": b["name_en"]}])

    # --- name similarity among individuals (blocking on first+last skeleton token)
    def keys_for(p: dict) -> set[str]:
        ks = set()
        for n in (p["name_en"], p["name_ar"]):
            toks = skeleton_tokens(n or "")
            if len(toks) >= 3:
                k = _block(toks)
                if k:
                    ks.add(k)
        return ks

    if universe is not None:
        index: dict[str, list[dict]] = defaultdict(list)
        for p in universe:
            if p["entity_type"] == "individual":
                for k in keys_for(p):
                    index[k].append(p)
        pairs = set()
        for block in index.values():
            if len(block) > 200:
                continue  # pathological block (very common names): left to exact-identifier matching
            for i in range(len(block)):
                for j in range(i + 1, len(block)):
                    pairs.add((block[i]["customer_id"], block[j]["customer_id"]) if str(block[i]["customer_id"]) < str(block[j]["customer_id"])
                              else (block[j]["customer_id"], block[i]["customer_id"]))
        by_id = {p["customer_id"]: p for p in universe}
        compare = [(by_id[a], by_id[b]) for a, b in pairs]
    else:
        compare = []
        for p in subjects:
            if p["entity_type"] != "individual":
                continue
            for k in keys_for(p):
                first, last = k.split("|")
                rows = db.execute(text(
                    """SELECT c.id AS customer_id, c.entity_id, c.entity_type, pr.name_en, pr.name_ar, pr.registration_number_hash
                       FROM entity_aliases a JOIN customers c ON c.entity_id = a.entity_id AND c.tenant_id = a.tenant_id
                       JOIN customer_profiles pr ON pr.customer_id = c.id AND pr.version = c.current_profile_version AND pr.tenant_id = c.tenant_id
                       WHERE a.tenant_id = :t AND a.skeleton LIKE :pfx AND a.skeleton LIKE :sfx AND c.id <> :me
                         AND c.entity_type = 'individual' LIMIT 200"""),
                    {"t": tenant_id, "pfx": f"{first} %", "sfx": f"% {last}", "me": p["customer_id"]}).mappings()
                compare.extend((p, dict(r)) for r in rows)
    for a, b in compare:
        if a["entity_id"] == b["entity_id"]:
            continue
        if a["registration_number_hash"] and a["registration_number_hash"] == b["registration_number_hash"]:
            continue  # handled above
        sim = max(name_similarity(x or "", y or "", min_token=0.85)
                  for x in (a["name_en"], a["name_ar"]) for y in (b["name_en"], b["name_ar"]))
        if sim >= min_sim:
            conflicts = []
            if a["registration_number_hash"] and b["registration_number_hash"]:
                conflicts.append({"field": "registration_number", "match": "different"})
            add(a, b, "name_similarity", sim, [{"field": "name", "similarity": round(sim, 3), "a": a["name_en"], "b": b["name_en"]}],
                conflicts)

    # --- screening (synthetic lists only in this build)
    screening = [dict(r) for r in db.execute(text(
        "SELECT id, list_name, name, skeleton, category, is_synthetic FROM screening_entries WHERE tenant_id = :t"),
        {"t": tenant_id}).mappings()]
    screen_rows = []
    if screening:
        sindex: dict[str, list[dict]] = defaultdict(list)
        for e in screening:
            toks = e["skeleton"].split(" ")
            if len(toks) >= 2:
                sindex[_block(toks)].append(e)
        for p in subjects:
            seen = set()
            for n in (p["name_en"], p["name_ar"]):
                toks = skeleton_tokens(n or "")
                k = _block(toks) if len(toks) >= 2 else None
                for e in sindex.get(k, []):
                    if e["id"] in seen:
                        continue
                    sim = name_similarity(n or "", e["name"], min_token=0.85)
                    if sim >= min_screen:
                        seen.add(e["id"])
                        screen_rows.append(dict(
                            id=uuid.uuid4(), tenant_id=tenant_id, entity_a_id=p["entity_id"], entity_b_id=e["id"],
                            customer_a_id=p["customer_id"], customer_b_id=None, match_kind="screening",
                            score=round(sim, 4), confidence="low" if sim < 0.97 else "medium",
                            matched_fields=[{"list": e["list_name"], "entry": e["name"], "category": e["category"],
                                             "synthetic_list": e["is_synthetic"]}],
                            conflicts=[], status="pending",
                        ))
    rows = list(candidates.values()) + screen_rows
    for i in range(0, len(rows), 2000):
        db.execute(insert(IdentityCandidate).values(rows[i : i + 2000]).on_conflict_do_nothing(constraint="uq_identity_pair"))
    return {"subjects": len(subjects), "candidates_considered": len(rows),
            "by_kind": {k: sum(1 for r in rows if r["match_kind"] == k) for k in
                        ("exact_identifier", "identifier_conflict", "name_similarity", "screening")}}
