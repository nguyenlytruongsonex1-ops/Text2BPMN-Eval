from __future__ import annotations

import argparse
import json
import random
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Tuple

from src.config_loader import PROJECT_ROOT, load_experiment_config, sha256_file
from src.ir_validator import extract_json_payload
from src.openrouter_client import OpenRouterClient
from src.run_generation import load_jsonl


def _safe_pid(pid: str) -> str:
    return pid.replace("/", "_").replace(" ", "_")


def _build_blind_schedule(
    docs: List[Dict[str, Any]],
    model_aliases: List[str],
    seed: int,
    run_idx: int = 1,
) -> Tuple[List[Dict[str, Any]], Dict[str, Dict[str, str]]]:
    """Deterministically anonymize model outputs into Sample_A / Sample_B per document."""
    rng = random.Random(seed)
    tasks: List[Dict[str, Any]] = []
    sealed_map: Dict[str, Dict[str, str]] = {}

    for idx, doc in enumerate(docs, start=1):
        pid = doc["process_id"]
        order = list(model_aliases)
        rng.shuffle(order)
        for slot_idx, alias in enumerate(order):
            slot_label = chr(ord("A") + slot_idx)  # A, B
            blind_id = f"BLIND_{idx:03d}_{slot_label}_run{run_idx}"
            sealed_map[blind_id] = {
                "process_id": pid,
                "model_alias": alias,
                "slot": slot_label,
                "run_index": str(run_idx),
            }
            tasks.append(
                {
                    "blind_sample_id": blind_id,
                    "process_id": pid,
                    "model_alias": alias,
                    "run_index": run_idx,
                    "doc": doc,
                }
            )
    return tasks, sealed_map


def _judge_one(
    client: OpenRouterClient,
    judge_model_id: str,
    judge_params: Dict[str, Any],
    blind_id: str,
    rep: int,
    prompt: str,
    auto_checks: Dict[str, Any],
    out_file: Path,
) -> Tuple[str, int, bool, Any, Any, List[Any], Any, Any]:
    call_params = dict(judge_params)
    if rep > 1 and "seed" in call_params:
        call_params["seed"] = int(call_params["seed"]) + (rep - 1)

    resp = client.chat_completion(
        model=judge_model_id,
        messages=[{"role": "user", "content": prompt}],
        params=call_params,
    )
    parsed_judge, clean_json, parse_err = extract_json_payload(resp.get("content", ""))

    # Store strictly under blind_sample_id (NO model_alias here!)
    record = {
        "blind_sample_id": blind_id,
        "repeat_index": rep,
        "timestamp_utc": datetime.now(timezone.utc).isoformat(),
        "judge_model_id": judge_model_id,
        "judge_params": call_params,
        "api_ok": resp.get("ok", False),
        "api_error": resp.get("error"),
        "served_model": resp.get("served_model"),
        "latency_ms": resp.get("latency_ms"),
        "usage": resp.get("usage"),
        "clean_json": clean_json,
        "parse_error": parse_err,
        "judge_output": parsed_judge,
        "judge_reasoning": resp.get("reasoning"),
        "raw_content": resp.get("content", ""),
        "auto_checks": auto_checks,
    }
    out_file.write_text(json.dumps(record, ensure_ascii=False, indent=2), encoding="utf-8")
    q3 = (parsed_judge.get("q3_semantic") or {}).get("overall") if parsed_judge else None
    q5 = (parsed_judge.get("q5_behavioral_fidelity") or {}).get("overall") if parsed_judge else None
    ces = [e.get("code") for e in (parsed_judge.get("critical_errors") or [])] if parsed_judge else []
    return (
        blind_id,
        rep,
        bool(record["api_ok"] and parsed_judge is not None),
        q3,
        q5,
        ces,
        record["latency_ms"],
        parse_err or record["api_error"],
    )


def stage_score(
    dataset_key: str,
    limit: int | None = None,
    resume: bool = True,
    stability_check: bool = False,
    workers: int = 4,
) -> None:
    """Stage 1: Blind independent 5-dimension scoring for each candidate JSON IR."""
    config = load_experiment_config()
    ds_path = PROJECT_ROOT / config["datasets"][dataset_key]["processed_file"]
    docs = load_jsonl(ds_path)
    if limit is not None:
        docs = docs[:limit]

    model_aliases = list(config["generation"]["models"].keys())
    judge_cfg = config["blind_judge"]
    prompt_template = (PROJECT_ROOT / judge_cfg["prompt_file"]).read_text(encoding="utf-8")

    gen_root = PROJECT_ROOT / "results" / dataset_key / "generations"
    eval_root = PROJECT_ROOT / "results" / dataset_key / "blind_eval"
    scores_dir = eval_root / ("stability_runs" if stability_check else "blind_scores")
    scores_dir.mkdir(parents=True, exist_ok=True)

    # Refuse to run new primary scoring if scores have already been locked
    lock_file = eval_root / "locked_blind_scores.jsonl"
    if not stability_check and lock_file.exists():
        raise RuntimeError(
            f"Scores are already LOCKED at {lock_file}. "
            "Protocol prohibits modifying scores after locking (cố định điểm)."
        )

    tasks, sealed_map = _build_blind_schedule(docs, model_aliases, seed=int(judge_cfg["blinding_seed"]))
    mapping_path = eval_root / "sealed_blind_mapping.json"
    if not stability_check:
        mapping_path.write_text(json.dumps(sealed_map, ensure_ascii=False, indent=2), encoding="utf-8")

    repeats = int(judge_cfg.get("stability_check_repeats", 2)) if stability_check else 1
    if stability_check:
        subset_n = int(judge_cfg.get("stability_check_subset_size", 10)) * len(model_aliases)
        tasks = tasks[:subset_n]

    client = OpenRouterClient()
    judge_model_id = judge_cfg["model_id"]
    judge_params = dict(judge_cfg["params"])

    jobs: List[Tuple[str, int, str, Dict[str, Any], Path]] = []
    for task in tasks:
        blind_id = task["blind_sample_id"]
        pid = task["process_id"]
        alias = task["model_alias"]
        run_idx = task["run_index"]

        gen_file = gen_root / alias / f"{_safe_pid(pid)}_run{run_idx}.json"
        if not gen_file.exists():
            print(f"  [WARN] Missing generation file: {gen_file} -> skipping", flush=True)
            continue
        gen_rec = json.loads(gen_file.read_text(encoding="utf-8"))

        # Strip ALL model-identifying metadata before sending to blind judge
        candidate_ir = gen_rec.get("parsed_ir")
        candidate_ir_str = (
            json.dumps(candidate_ir, ensure_ascii=False, indent=2)
            if candidate_ir is not None
            else f"<INVALID_JSON_OUTPUT>\n{gen_rec.get('raw_content', '')[:3000]}"
        )
        auto_checks = {
            "q1_validity": gen_rec.get("q1_validity"),
            "q2_syntactic": gen_rec.get("q2_syntactic"),
            "q4_pragmatic_proxies": gen_rec.get("q4_pragmatic_proxies"),
        }
        ref_annot = task["doc"].get("reference_annotations") or "None provided"

        prompt = (
            prompt_template.replace("{{BLIND_SAMPLE_ID}}", blind_id)
            .replace("{{PROCESS_TEXT}}", task["doc"]["text"])
            .replace("{{REFERENCE_ANNOTATIONS}}", json.dumps(ref_annot, ensure_ascii=False, indent=2))
            .replace("{{AUTO_CHECKS_JSON}}", json.dumps(auto_checks, ensure_ascii=False, indent=2))
            .replace("{{CANDIDATE_IR_JSON}}", candidate_ir_str)
        )

        for rep in range(1, repeats + 1):
            suffix = f"_rep{rep}" if stability_check else ""
            out_file = scores_dir / f"{blind_id}{suffix}.json"
            if resume and out_file.exists():
                prev = json.loads(out_file.read_text(encoding="utf-8"))
                if prev.get("api_ok") and prev.get("judge_output") is not None:
                    continue
            jobs.append((blind_id, rep, prompt, auto_checks, out_file))

    print(
        f"[Stage 1: Blind Score] dataset={dataset_key}, judge={judge_model_id} "
        f"(reasoning={judge_params.get('reasoning')}), pending_jobs={len(jobs)}, workers={workers}",
        flush=True,
    )
    if not jobs:
        print("All scheduled blind judgments already exist.", flush=True)
        return

    done = 0
    with ThreadPoolExecutor(max_workers=max(1, workers)) as pool:
        futures = [
            pool.submit(
                _judge_one,
                client,
                judge_model_id,
                judge_params,
                bid,
                rep,
                pr,
                ac,
                of,
            )
            for (bid, rep, pr, ac, of) in jobs
        ]
        for fut in as_completed(futures):
            done += 1
            bid, rep, ok, q3, q5, ces, lat, err = fut.result()
            if ok:
                print(
                    f"  [{done}/{len(jobs)}] {bid} (rep{rep}) -> Q3={q3} | Q5={q5} | CE={ces} | latency={lat}ms",
                    flush=True,
                )
            else:
                print(f"  [{done}/{len(jobs)}] {bid} (rep{rep}) -> [ERROR] {err}", flush=True)


def stage_lock(dataset_key: str) -> None:
    """Stage 2 (Cố định điểm): Freeze blind scores into a SHA-256 verified immutable file."""
    eval_root = PROJECT_ROOT / "results" / dataset_key / "blind_eval"
    scores_dir = eval_root / "blind_scores"
    lock_file = eval_root / "locked_blind_scores.jsonl"
    sha_file = eval_root / "locked_blind_scores.sha256"

    if lock_file.exists():
        raise RuntimeError(f"Scores are already locked at {lock_file}. Refusing to overwrite.")

    score_files = sorted(scores_dir.glob("BLIND_*.json"))
    if not score_files:
        raise RuntimeError(f"No blind score files found in {scores_dir}. Run --stage score first.")

    with lock_file.open("w", encoding="utf-8") as out:
        for sf in score_files:
            rec = json.loads(sf.read_text(encoding="utf-8"))
            out.write(json.dumps(rec, ensure_ascii=False, sort_keys=True) + "\n")

    digest = sha256_file(lock_file)
    meta = {
        "locked_at_utc": datetime.now(timezone.utc).isoformat(),
        "num_blind_records": len(score_files),
        "locked_file": str(lock_file.relative_to(PROJECT_ROOT)),
        "sha256": digest,
        "policy": "Scores are frozen (cố định điểm) prior to unblinding. Never modify after comparing 9B vs 27B.",
    }
    sha_file.write_text(json.dumps(meta, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"[Stage 2: Cố định điểm] Locked {len(score_files)} blind records.")
    print(f"  File   : {lock_file}")
    print(f"  SHA-256: {digest}")


def verify_lock_integrity(dataset_key: str) -> List[Dict[str, Any]]:
    eval_root = PROJECT_ROOT / "results" / dataset_key / "blind_eval"
    lock_file = eval_root / "locked_blind_scores.jsonl"
    sha_file = eval_root / "locked_blind_scores.sha256"
    if not lock_file.exists() or not sha_file.exists():
        raise RuntimeError("Locked scores not found. Run --stage lock before unblinding/diff.")
    meta = json.loads(sha_file.read_text(encoding="utf-8"))
    actual = sha256_file(lock_file)
    if actual != meta["sha256"]:
        raise RuntimeError(
            f"INTEGRITY VIOLATION: locked_blind_scores.jsonl SHA-256 mismatch! "
            f"Expected {meta['sha256']}, got {actual}."
        )
    return load_jsonl(lock_file)


def _compute_ir_diff(ir_9b: Dict[str, Any] | None, ir_27b: Dict[str, Any] | None) -> Dict[str, Any]:
    if ir_9b is None or ir_27b is None:
        return {
            "comparable": False,
            "note": "One or both IRs failed JSON parsing",
            "ir_9b_valid": ir_9b is not None,
            "ir_27b_valid": ir_27b is not None,
        }

    acts_9b = [a.get("name", "") for a in (ir_9b.get("activities") or []) if isinstance(a, dict)]
    acts_27b = [a.get("name", "") for a in (ir_27b.get("activities") or []) if isinstance(a, dict)]
    gw_9b = [f"{g.get('type')}:{g.get('role')}" for g in (ir_9b.get("gateways") or []) if isinstance(g, dict)]
    gw_27b = [f"{g.get('type')}:{g.get('role')}" for g in (ir_27b.get("gateways") or []) if isinstance(g, dict)]
    roles_9b = [r.get("name", "") for r in (ir_9b.get("roles") or []) if isinstance(r, dict)]
    roles_27b = [r.get("name", "") for r in (ir_27b.get("roles") or []) if isinstance(r, dict)]

    return {
        "comparable": True,
        "activity_count_delta_9b_minus_27b": len(acts_9b) - len(acts_27b),
        "gateway_count_delta_9b_minus_27b": len(gw_9b) - len(gw_27b),
        "loop_count_delta_9b_minus_27b": len(ir_9b.get("loops") or []) - len(ir_27b.get("loops") or []),
        "role_count_delta_9b_minus_27b": len(roles_9b) - len(roles_27b),
        "gateways_9b": gw_9b,
        "gateways_27b": gw_27b,
        "roles_9b": roles_9b,
        "roles_27b": roles_27b,
        "activities_9b": acts_9b,
        "activities_27b": acts_27b,
    }


def stage_diff(dataset_key: str) -> None:
    """Stage 3: Verify SHA-256 lock, unblind 9B vs 27B, and highlight differences for rubric verification."""
    locked_records = verify_lock_integrity(dataset_key)
    config = load_experiment_config()
    eval_root = PROJECT_ROOT / "results" / dataset_key / "blind_eval"
    gen_root = PROJECT_ROOT / "results" / dataset_key / "generations"
    diff_root = PROJECT_ROOT / "results" / dataset_key / "diff_audit"
    diff_root.mkdir(parents=True, exist_ok=True)

    sealed_map = json.loads((eval_root / "sealed_blind_mapping.json").read_text(encoding="utf-8"))
    ds_docs = {
        d["process_id"]: d
        for d in load_jsonl(PROJECT_ROOT / config["datasets"][dataset_key]["processed_file"])
    }

    by_pid: Dict[str, Dict[str, Dict[str, Any]]] = {}
    for rec in locked_records:
        bid = rec["blind_sample_id"]
        info = sealed_map[bid]
        pid = info["process_id"]
        alias = info["model_alias"]
        by_pid.setdefault(pid, {})[alias] = rec

    audit_rows: List[Dict[str, Any]] = []
    for pid in sorted(by_pid.keys()):
        pair = by_pid[pid]
        rec_9b = pair.get("qwen3.5-9b")
        rec_27b = pair.get("qwen3.5-27b")

        gen_9b_path = gen_root / "qwen3.5-9b" / f"{_safe_pid(pid)}_run1.json"
        gen_27b_path = gen_root / "qwen3.5-27b" / f"{_safe_pid(pid)}_run1.json"
        ir_9b = json.loads(gen_9b_path.read_text(encoding="utf-8")).get("parsed_ir") if gen_9b_path.exists() else None
        ir_27b = json.loads(gen_27b_path.read_text(encoding="utf-8")).get("parsed_ir") if gen_27b_path.exists() else None

        jo_9b = (rec_9b or {}).get("judge_output") or {}
        jo_27b = (rec_27b or {}).get("judge_output") or {}

        q3_9b = (jo_9b.get("q3_semantic") or {}).get("overall")
        q3_27b = (jo_27b.get("q3_semantic") or {}).get("overall")
        q5_9b = (jo_9b.get("q5_behavioral_fidelity") or {}).get("overall")
        q5_27b = (jo_27b.get("q5_behavioral_fidelity") or {}).get("overall")

        ce_9b = [e.get("code") for e in (jo_9b.get("critical_errors") or [])]
        ce_27b = [e.get("code") for e in (jo_27b.get("critical_errors") or [])]

        ir_diff = _compute_ir_diff(ir_9b, ir_27b)
        needs_review = (
            (q3_9b != q3_27b)
            or (q5_9b != q5_27b)
            or (set(ce_9b) != set(ce_27b))
            or (ir_diff.get("gateways_9b") != ir_diff.get("gateways_27b"))
        )

        audit_rows.append(
            {
                "process_id": pid,
                "source_text": ds_docs.get(pid, {}).get("text", ""),
                "complexity_features": ds_docs.get(pid, {}).get("complexity_features", {}),
                "needs_rubric_verification": needs_review,
                "locked_scores_9b": {
                    "q1": ((rec_9b or {}).get("auto_checks") or {}).get("q1_validity", {}).get("passed"),
                    "q2": ((rec_9b or {}).get("auto_checks") or {}).get("q2_syntactic", {}).get("passed"),
                    "q3": q3_9b,
                    "q4_clarity": (jo_9b.get("q4_pragmatic_clarity") or {}).get("overall"),
                    "q5": q5_9b,
                    "critical_errors": jo_9b.get("critical_errors") or [],
                    "uncertain_cases": jo_9b.get("uncertain_cases") or [],
                },
                "locked_scores_27b": {
                    "q1": ((rec_27b or {}).get("auto_checks") or {}).get("q1_validity", {}).get("passed"),
                    "q2": ((rec_27b or {}).get("auto_checks") or {}).get("q2_syntactic", {}).get("passed"),
                    "q3": q3_27b,
                    "q4_clarity": (jo_27b.get("q4_pragmatic_clarity") or {}).get("overall"),
                    "q5": q5_27b,
                    "critical_errors": jo_27b.get("critical_errors") or [],
                    "uncertain_cases": jo_27b.get("uncertain_cases") or [],
                },
                "structural_diff": ir_diff,
            }
        )

    out_audit = diff_root / "unblinded_diff_audit.json"
    out_audit.write_text(json.dumps(audit_rows, ensure_ascii=False, indent=2), encoding="utf-8")

    # Export stratified manual spot-check worksheet (10–15 items)
    spot_n = min(int(config["blind_judge"].get("manual_spot_check_size", 12)), len(audit_rows))
    flagged = [r for r in audit_rows if r["needs_rubric_verification"]]
    unflagged = [r for r in audit_rows if not r["needs_rubric_verification"]]
    spot_subset = flagged[: max(1, (spot_n * 2) // 3)] + unflagged[: max(0, spot_n - (spot_n * 2) // 3)]
    spot_subset = spot_subset[:spot_n]

    md_lines = [
        f"# Manual Spot-Check Worksheet ({dataset_key} — {len(spot_subset)} processes)",
        "",
        "> Verify differences strictly against the **source text** and **rubric**. Do NOT modify `locked_blind_scores.jsonl`.",
        "",
    ]
    for item in spot_subset:
        s9, s27 = item["locked_scores_9b"], item["locked_scores_27b"]
        md_lines.extend(
            [
                f"## {item['process_id']}",
                f"**Source text:** {item['source_text']}",
                f"- **9B (Locked):** Q1={s9['q1']}, Q2={s9['q2']}, Q3={s9['q3']}, Q5={s9['q5']}, CE={[e.get('code') for e in s9['critical_errors']]}",
                f"- **27B (Locked):** Q1={s27['q1']}, Q2={s27['q2']}, Q3={s27['q3']}, Q5={s27['q5']}, CE={[e.get('code') for e in s27['critical_errors']]}",
                f"- **Gateways 9B vs 27B:** `{item['structural_diff'].get('gateways_9b')}` vs `{item['structural_diff'].get('gateways_27b')}`",
                "- **Human Reviewer Score (Q3 / Q5 / CE / Notes):** `___ / ___ / ___`",
                "",
            ]
        )
    spot_path = diff_root / "manual_spot_check_worksheet.md"
    spot_path.write_text("\n".join(md_lines), encoding="utf-8")

    print(f"[Stage 3: Unblind & Diff Audit] SHA-256 lock verified!")
    print(f"  Diff audit JSON   : {out_audit} ({len(audit_rows)} processes, {len(flagged)} flagged for verification)")
    print(f"  Spot-check sheet  : {spot_path}")


def main() -> None:
    parser = argparse.ArgumentParser(description="Run 3-stage anti-bias blind evaluation protocol.")
    parser.add_argument("--dataset", default="pilot_pet", choices=["pilot_pet", "main_study"])
    parser.add_argument("--stage", required=True, choices=["score", "lock", "diff"])
    parser.add_argument("--limit", type=int, default=None)
    parser.add_argument("--no-resume", action="store_true")
    parser.add_argument("--stability-check", action="store_true", help="Run repeat-scoring internal stability check.")
    parser.add_argument("--workers", type=int, default=4, help="Concurrent API workers (default: 4).")
    args = parser.parse_args()

    if args.stage == "score":
        stage_score(
            dataset_key=args.dataset,
            limit=args.limit,
            resume=not args.no_resume,
            stability_check=args.stability_check,
            workers=args.workers,
        )
    elif args.stage == "lock":
        stage_lock(dataset_key=args.dataset)
    elif args.stage == "diff":
        stage_diff(dataset_key=args.dataset)


if __name__ == "__main__":
    main()
