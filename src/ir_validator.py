from __future__ import annotations

import json
import re
from collections import defaultdict, deque
from typing import Any, Dict, List, Optional, Set, Tuple

REQUIRED_TOP_KEYS = (
    "process_id",
    "roles",
    "activities",
    "gateways",
    "loops",
    "sequence_flows",
    "end_events",
)


def extract_json_payload(raw_text: str) -> Tuple[Optional[Dict[str, Any]], bool, Optional[str]]:
    """Parse JSON from model output; record whether output was clean JSON without fences."""
    stripped = (raw_text or "").strip()
    if not stripped:
        return None, False, "Empty model output"

    # Attempt direct parse first
    try:
        obj = json.loads(stripped)
        if isinstance(obj, dict):
            return obj, True, None
        return None, False, f"Top-level JSON is {type(obj).__name__}, expected object"
    except json.JSONDecodeError:
        pass

    # Fallback: extract fenced JSON block (recorded as had_clean_json=False)
    fence_match = re.search(r"```(?:json)?\s*(\{.*?\})\s*```", stripped, flags=re.DOTALL | re.IGNORECASE)
    if fence_match:
        try:
            obj = json.loads(fence_match.group(1))
            if isinstance(obj, dict):
                return obj, False, None
        except json.JSONDecodeError as e:
            return None, False, f"Invalid JSON inside fence: {e}"

    # Fallback: outer braces slice
    first, last = stripped.find("{"), stripped.rfind("}")
    if first != -1 and last > first:
        try:
            obj = json.loads(stripped[first : last + 1])
            if isinstance(obj, dict):
                return obj, False, None
        except json.JSONDecodeError as e:
            return None, False, f"JSON parse error: {e}"

    return None, False, "No valid JSON object found"


def evaluate_code_dimensions(raw_text: str) -> Dict[str, Any]:
    """Compute deterministic code-level checks directly on JSON IR: Q1 (Validity), Q2 (Syntactic), Q4 (Pragmatic proxies).

    Note: Deterministic JSON IR -> BPMN 2.0 XML translation lives in src/ir_to_bpmn.py
    and is verified independently via unit tests rather than bundled into model scoring.
    """
    ir, clean_json, parse_err = extract_json_payload(raw_text)

    q1_errors: List[str] = []
    q2_errors: List[str] = []

    if ir is None:
        return {
            "parsed_ir": None,
            "q1_validity": {
                "passed": False,
                "json_parse_ok": False,
                "clean_json_no_fence": False,
                "schema_ok": False,
                "referential_integrity_ok": False,
                "errors": [parse_err or "JSON parse failed"],
            },
            "q2_syntactic": {
                "passed": False,
                "has_start_outgoing": False,
                "has_end_incoming": False,
                "isolated_nodes": [],
                "unreachable_from_start": [],
                "cannot_reach_end": [],
                "gateway_degree_warnings": [],
                "errors": ["Cannot evaluate Q2: invalid JSON IR"],
            },
            "q4_pragmatic_proxies": {},
        }

    # --- Q1: Schema & Referential Integrity ---
    for key in REQUIRED_TOP_KEYS:
        if key not in ir:
            q1_errors.append(f"Missing required key: {key}")

    roles = ir.get("roles") if isinstance(ir.get("roles"), list) else []
    activities = ir.get("activities") if isinstance(ir.get("activities"), list) else []
    gateways = ir.get("gateways") if isinstance(ir.get("gateways"), list) else []
    loops = ir.get("loops") if isinstance(ir.get("loops"), list) else []
    flows = ir.get("sequence_flows") if isinstance(ir.get("sequence_flows"), list) else []
    end_events = ir.get("end_events") if isinstance(ir.get("end_events"), list) else []

    if not activities:
        q1_errors.append("activities must be a non-empty list")
    if not flows:
        q1_errors.append("sequence_flows must be a non-empty list")
    if not end_events:
        q1_errors.append("end_events must be a non-empty list")

    role_ids: Set[str] = set()
    act_ids: Set[str] = set()
    gw_ids: Set[str] = set()
    end_ids: Set[str] = {str(e) for e in end_events if isinstance(e, str) and e.strip()}

    evidence_total = 0
    evidence_present = 0

    for idx, r in enumerate(roles):
        if not isinstance(r, dict) or not r.get("id") or not r.get("name"):
            q1_errors.append(f"roles[{idx}] missing id or name")
            continue
        rid = str(r["id"])
        if rid in role_ids:
            q1_errors.append(f"Duplicate role id: {rid}")
        role_ids.add(rid)
        evidence_total += 1
        if isinstance(r.get("evidence"), str) and r["evidence"].strip():
            evidence_present += 1

    for idx, a in enumerate(activities):
        if not isinstance(a, dict) or not a.get("id") or not a.get("name"):
            q1_errors.append(f"activities[{idx}] missing id or name")
            continue
        aid = str(a["id"])
        if aid in act_ids:
            q1_errors.append(f"Duplicate activity id: {aid}")
        act_ids.add(aid)
        evidence_total += 1
        if isinstance(a.get("evidence"), str) and a["evidence"].strip():
            evidence_present += 1

    for idx, g in enumerate(gateways):
        if not isinstance(g, dict) or not g.get("id"):
            q1_errors.append(f"gateways[{idx}] missing id")
            continue
        gid = str(g["id"])
        if gid in gw_ids:
            q1_errors.append(f"Duplicate gateway id: {gid}")
        gw_ids.add(gid)
        if str(g.get("type") or "").upper() not in {"XOR", "AND"}:
            q1_errors.append(f"gateway {gid} invalid type: {g.get('type')}")
        if str(g.get("role") or "").lower() not in {"split", "join"}:
            q1_errors.append(f"gateway {gid} invalid role: {g.get('role')}")
        evidence_total += 1
        if isinstance(g.get("evidence"), str) and g["evidence"].strip():
            evidence_present += 1

    schema_ok = len(q1_errors) == 0

    # Referential integrity
    ref_errors: List[str] = []
    valid_nodes: Set[str] = {"START"} | act_ids | gw_ids | end_ids
    for a in activities:
        if isinstance(a, dict) and a.get("role_id") is not None:
            if str(a["role_id"]) not in role_ids:
                ref_errors.append(f"Activity {a.get('id')} references unknown role_id {a.get('role_id')}")

    for idx, fl in enumerate(flows):
        if not isinstance(fl, dict):
            ref_errors.append(f"sequence_flows[{idx}] is not an object")
            continue
        src, dst = str(fl.get("from") or ""), str(fl.get("to") or "")
        if src not in valid_nodes:
            ref_errors.append(f"sequence_flows[{idx}] unknown from={src}")
        if dst not in valid_nodes:
            ref_errors.append(f"sequence_flows[{idx}] unknown to={dst}")
        evidence_total += 1
        if isinstance(fl.get("evidence"), str) and fl["evidence"].strip():
            evidence_present += 1

    for idx, lp in enumerate(loops):
        if not isinstance(lp, dict):
            ref_errors.append(f"loops[{idx}] is not an object")
            continue
        entry = str(lp.get("entry") or "")
        if entry and entry not in (act_ids | gw_ids):
            ref_errors.append(f"loops[{idx}] unknown entry={entry}")
        for b in lp.get("body") or []:
            if str(b) not in (act_ids | gw_ids):
                ref_errors.append(f"loops[{idx}] unknown body node={b}")
        evidence_total += 1
        if isinstance(lp.get("evidence"), str) and lp["evidence"].strip():
            evidence_present += 1

    ref_ok = len(ref_errors) == 0
    q1_errors.extend(ref_errors)
    q1_passed = schema_ok and ref_ok

    # --- Q2: Syntactic Graph Checks ---
    adj: Dict[str, List[str]] = defaultdict(list)
    rev_adj: Dict[str, List[str]] = defaultdict(list)
    in_deg: Dict[str, int] = defaultdict(int)
    out_deg: Dict[str, int] = defaultdict(int)

    for fl in flows:
        if not isinstance(fl, dict):
            continue
        src, dst = str(fl.get("from") or ""), str(fl.get("to") or "")
        if src in valid_nodes and dst in valid_nodes:
            adj[src].append(dst)
            rev_adj[dst].append(src)
            out_deg[src] += 1
            in_deg[dst] += 1

    has_start_out = out_deg["START"] >= 1
    if not has_start_out:
        q2_errors.append("No outgoing sequence flow from START")

    connected_ends = [e for e in end_ids if in_deg[e] >= 1]
    has_end_in = len(connected_ends) >= 1
    if not has_end_in:
        q2_errors.append("No incoming sequence flow to any end_event")

    core_nodes = sorted(act_ids | gw_ids)
    isolated_nodes = [n for n in core_nodes if in_deg[n] == 0 and out_deg[n] == 0]
    if isolated_nodes:
        q2_errors.append(f"Isolated nodes: {isolated_nodes}")

    # BFS from START
    reachable_from_start: Set[str] = set()
    q = deque(["START"])
    reachable_from_start.add("START")
    while q:
        cur = q.popleft()
        for nxt in adj.get(cur, []):
            if nxt not in reachable_from_start:
                reachable_from_start.add(nxt)
                q.append(nxt)

    unreachable_from_start = [n for n in core_nodes if n not in reachable_from_start]
    if unreachable_from_start:
        q2_errors.append(f"Unreachable from START: {unreachable_from_start}")

    # Reverse BFS from end_events
    can_reach_end: Set[str] = set(end_ids)
    rq = deque(end_ids)
    while rq:
        cur = rq.popleft()
        for prv in rev_adj.get(cur, []):
            if prv not in can_reach_end:
                can_reach_end.add(prv)
                rq.append(prv)

    cannot_reach_end = [n for n in core_nodes if n not in can_reach_end]
    if cannot_reach_end:
        q2_errors.append(f"Cannot reach any end_event: {cannot_reach_end}")

    if not any(e in reachable_from_start for e in end_ids):
        q2_errors.append("No path from START to any end_event")

    gw_warnings: List[str] = []
    for g in gateways:
        if not isinstance(g, dict) or not g.get("id"):
            continue
        gid = str(g["id"])
        role = str(g.get("role") or "").lower()
        if role == "split" and out_deg[gid] < 2:
            gw_warnings.append(f"Split gateway {gid} has out_degree={out_deg[gid]} (<2)")
        if role == "join" and in_deg[gid] < 2:
            gw_warnings.append(f"Join gateway {gid} has in_degree={in_deg[gid]} (<2)")

    q2_passed = len(q2_errors) == 0

    # --- Q4: Pragmatic Structural Proxies ---
    act_names = [str(a.get("name") or "").strip() for a in activities if isinstance(a, dict)]
    word_counts = [len(nm.split()) for nm in act_names if nm]
    avg_label_words = round(sum(word_counts) / len(word_counts), 2) if word_counts else 0.0
    duplicate_labels = len(act_names) - len(set(nm.lower() for nm in act_names))
    n_nodes = len(act_ids) + len(gw_ids) + 1 + len(end_ids)
    n_edges = len(flows)
    density = round(n_edges / (n_nodes * (n_nodes - 1)), 4) if n_nodes > 1 else 0.0
    gw_degrees = [in_deg[g] + out_deg[g] for g in gw_ids]
    avg_gw_degree = round(sum(gw_degrees) / len(gw_degrees), 2) if gw_degrees else 0.0

    q4_proxies = {
        "num_roles": len(role_ids),
        "num_activities": len(act_ids),
        "num_gateways": len(gw_ids),
        "num_xor_gateways": sum(1 for g in gateways if isinstance(g, dict) and str(g.get("type", "")).upper() == "XOR"),
        "num_and_gateways": sum(1 for g in gateways if isinstance(g, dict) and str(g.get("type", "")).upper() == "AND"),
        "num_loops": len(loops),
        "num_sequence_flows": n_edges,
        "num_end_events": len(end_ids),
        "graph_density": density,
        "avg_gateway_degree": avg_gw_degree,
        "avg_activity_label_words": avg_label_words,
        "duplicate_activity_labels": duplicate_labels,
        "evidence_coverage": round(evidence_present / evidence_total, 4) if evidence_total else 0.0,
    }

    return {
        "parsed_ir": ir,
        "q1_validity": {
            "passed": q1_passed,
            "json_parse_ok": True,
            "clean_json_no_fence": clean_json,
            "schema_ok": schema_ok,
            "referential_integrity_ok": ref_ok,
            "errors": q1_errors,
        },
        "q2_syntactic": {
            "passed": q2_passed,
            "has_start_outgoing": has_start_out,
            "has_end_incoming": has_end_in,
            "isolated_nodes": isolated_nodes,
            "unreachable_from_start": unreachable_from_start,
            "cannot_reach_end": cannot_reach_end,
            "gateway_degree_warnings": gw_warnings,
            "errors": q2_errors,
        },
        "q4_pragmatic_proxies": q4_proxies,
    }
