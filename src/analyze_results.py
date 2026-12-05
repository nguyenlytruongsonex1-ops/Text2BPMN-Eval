from __future__ import annotations

import argparse
import csv
import json
import math
import random
from collections import Counter, defaultdict
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

from src.config_loader import PROJECT_ROOT, load_experiment_config
from src.run_blind_judge import verify_lock_integrity
from src.run_generation import load_jsonl


def _average_ranks(values: List[float]) -> List[float]:
    n = len(values)
    indexed = sorted(enumerate(values), key=lambda x: x[1])
    ranks = [0.0] * n
    i = 0
    while i < n:
        j = i
        while j + 1 < n and indexed[j + 1][1] == indexed[i][1]:
            j += 1
        avg_r = (i + j) / 2.0 + 1.0
        for k in range(i, j + 1):
            ranks[indexed[k][0]] = avg_r
        i = j + 1
    return ranks


def spearman_corr(xs: List[float], ys: List[float]) -> Tuple[Optional[float], Optional[float]]:
    """Compute exact Spearman rank correlation rho and approximate two-sided p-value (pure Python)."""
    n = len(xs)
    if n < 3:
        return None, None
    rx = _average_ranks(xs)
    ry = _average_ranks(ys)
    mx = sum(rx) / n
    my = sum(ry) / n
    num = sum((a - mx) * (b - my) for a, b in zip(rx, ry))
    dx = math.sqrt(sum((a - mx) ** 2 for a in rx))
    dy = math.sqrt(sum((b - my) ** 2 for b in ry))
    if dx == 0 or dy == 0:
        return None, None
    rho = num / (dx * dy)
    rho = max(-1.0, min(1.0, rho))
    # Normal/t approximation for p-value
    if abs(rho) >= 1.0:
        return round(rho, 4), 0.0
    t_stat = rho * math.sqrt((n - 2) / (1.0 - rho * rho))
    # Two-sided normal approx using erfc (conservative for small n; bootstrap CI also reported)
    p_val = math.erfc(abs(t_stat) / math.sqrt(2.0))
    return round(rho, 4), round(p_val, 4)


def bootstrap_spearman_ci(
    xs: List[float], ys: List[float], n_boot: int = 500, seed: int = 42
) -> Tuple[Optional[float], Optional[float]]:
    n = len(xs)
    if n < 5:
        return None, None
    rng = random.Random(seed)
    boots: List[float] = []
    for _ in range(n_boot):
        idxs = [rng.randrange(n) for _ in range(n)]
        bx = [xs[i] for i in idxs]
        by = [ys[i] for i in idxs]
        r, _ = spearman_corr(bx, by)
        if r is not None:
            boots.append(r)
    if len(boots) < 20:
        return None, None
    boots.sort()
    lo = boots[int(0.025 * len(boots))]
    hi = boots[int(0.975 * len(boots))]
    return round(lo, 4), round(hi, 4)


def _mean(vals: List[float]) -> Optional[float]:
    return round(sum(vals) / len(vals), 3) if vals else None


def analyze_dataset(dataset_key: str) -> Path:
    config = load_experiment_config()
    locked_records = verify_lock_integrity(dataset_key)

    eval_root = PROJECT_ROOT / "results" / dataset_key / "blind_eval"
    reports_dir = PROJECT_ROOT / "results" / dataset_key / "reports"
    reports_dir.mkdir(parents=True, exist_ok=True)

    sealed_map = json.loads((eval_root / "sealed_blind_mapping.json").read_text(encoding="utf-8"))
    docs_by_pid = {
        d["process_id"]: d
        for d in load_jsonl(PROJECT_ROOT / config["datasets"][dataset_key]["processed_file"])
    }

    rows: List[Dict[str, Any]] = []
    for rec in locked_records:
        bid = rec["blind_sample_id"]
        info = sealed_map[bid]
        pid = info["process_id"]
        alias = info["model_alias"]
        doc = docs_by_pid.get(pid, {})
        feats = doc.get("complexity_features") or {}
        auto = rec.get("auto_checks") or {}
        jo = rec.get("judge_output") or {}

        q1 = bool((auto.get("q1_validity") or {}).get("passed"))
        q2 = bool((auto.get("q2_syntactic") or {}).get("passed"))
        q3_obj = jo.get("q3_semantic") or {}
        q3 = q3_obj.get("overall")
        q4_clarity = (jo.get("q4_pragmatic_clarity") or {}).get("overall")
        q5 = (jo.get("q5_behavioral_fidelity") or {}).get("overall")
        ces = [e.get("code") for e in (jo.get("critical_errors") or []) if isinstance(e, dict) and e.get("code")]
        unc = jo.get("uncertain_cases") or []
        constructs = jo.get("construct_scores") or {}

        rows.append(
            {
                "process_id": pid,
                "model_alias": alias,
                "q1": q1,
                "q2": q2,
                "q3": q3,
                "s1": q3_obj.get("s1_activity_completeness"),
                "s2": q3_obj.get("s2_no_hallucination"),
                "s3": q3_obj.get("s3_conditions"),
                "s4": q3_obj.get("s4_roles"),
                "s5": q3_obj.get("s5_sequence_alignment"),
                "q4_clarity": q4_clarity,
                "q5": q5,
                "critical_errors": ces,
                "has_ce": len(ces) > 0,
                "has_uncertain": len(unc) > 0,
                "constructs": constructs,
                "F1": feats.get("F1_text_length_words"),
                "F2": feats.get("F2_num_activities"),
                "F3": feats.get("F3_num_gateways_xor_and"),
                "F4": feats.get("F4_num_unique_roles"),
                "F5": 1 if feats.get("F5_has_loop_cue") else 0,
                "F6": feats.get("F6_num_flow_relations"),
            }
        )

    # Save tidy CSV for reviewers
    csv_path = reports_dir / "evaluation_scores_table.csv"
    fieldnames = [
        "process_id", "model_alias", "q1", "q2", "q3", "s1", "s2", "s3", "s4", "s5",
        "q4_clarity", "q5", "has_ce", "has_uncertain", "F1", "F2", "F3", "F4", "F5", "F6",
    ]
    with csv_path.open("w", encoding="utf-8", newline="") as f:
        w = csv.DictWriter(f, fieldnames=fieldnames)
        w.writeheader()
        for r in rows:
            w.writerow({k: r.get(k) for k in fieldnames})

    # --- RQ1.1: Model capability summary & sensitivity ---
    thresholds = config["evaluation_thresholds"]["sensitivity_thresholds"]
    model_summaries: Dict[str, Any] = {}
    for alias in sorted({r["model_alias"] for r in rows}):
        sub = [r for r in rows if r["model_alias"] == alias]
        n = len(sub)
        good_ir_sens = {}
        for th in thresholds:
            cnt = sum(
                1
                for r in sub
                if r["q1"] and r["q2"] and (r["q3"] or 0) >= th and not r["has_ce"]
            )
            good_ir_sens[f"threshold_{th}"] = {"count": cnt, "rate": round(cnt / n, 4) if n else 0.0}

        # Per-construct breakdown
        construct_stats: Dict[str, Any] = {}
        for cname in ["sequential", "xor", "and", "loop", "multi_role"]:
            cscores = [
                r["constructs"][cname]["score"]
                for r in sub
                if isinstance(r["constructs"].get(cname), dict)
                and r["constructs"][cname].get("present_in_text")
                and isinstance(r["constructs"][cname].get("score"), (int, float))
            ]
            construct_stats[cname] = {"n_present": len(cscores), "mean_score": _mean(cscores)}

        ce_counter = Counter(code for r in sub for code in r["critical_errors"])
        model_summaries[alias] = {
            "n_processes": n,
            "q1_pass_rate": round(sum(1 for r in sub if r["q1"]) / n, 4) if n else 0.0,
            "q2_pass_rate": round(sum(1 for r in sub if r["q2"]) / n, 4) if n else 0.0,
            "q3_mean": _mean([r["q3"] for r in sub if isinstance(r["q3"], (int, float))]),
            "s1_mean": _mean([r["s1"] for r in sub if isinstance(r["s1"], (int, float))]),
            "s2_mean": _mean([r["s2"] for r in sub if isinstance(r["s2"], (int, float))]),
            "s3_mean": _mean([r["s3"] for r in sub if isinstance(r["s3"], (int, float))]),
            "s4_mean": _mean([r["s4"] for r in sub if isinstance(r["s4"], (int, float))]),
            "s5_mean": _mean([r["s5"] for r in sub if isinstance(r["s5"], (int, float))]),
            "q4_clarity_mean": _mean([r["q4_clarity"] for r in sub if isinstance(r["q4_clarity"], (int, float))]),
            "q5_mean": _mean([r["q5"] for r in sub if isinstance(r["q5"], (int, float))]),
            "uncertain_rate": round(sum(1 for r in sub if r["has_uncertain"]) / n, 4) if n else 0.0,
            "good_ir_sensitivity": good_ir_sens,
            "construct_profile": construct_stats,
            "critical_error_counts": {f"CE{i}": ce_counter.get(f"CE{i}", 0) for i in range(1, 9)},
        }

    # --- RQ1.2: Spearman complexity-quality correlation (for primary 9B) & F1–F6 multicollinearity ---
    primary_rows = [r for r in rows if r["model_alias"] == "qwen3.5-9b"]
    feature_keys = ["F1", "F2", "F3", "F4", "F5", "F6"]
    complexity_corr: Dict[str, Any] = {}
    for fk in feature_keys:
        complexity_corr[fk] = {}
        for target in ["q3", "q5"]:
            pairs = [
                (float(r[fk]), float(r[target]))
                for r in primary_rows
                if r[fk] is not None and isinstance(r[target], (int, float))
            ]
            xs = [p[0] for p in pairs]
            ys = [p[1] for p in pairs]
            rho, pval = spearman_corr(xs, ys)
            ci_lo, ci_hi = bootstrap_spearman_ci(xs, ys)
            complexity_corr[fk][target] = {
                "n": len(pairs),
                "spearman_rho": rho,
                "p_approx": pval,
                "ci95": [ci_lo, ci_hi],
            }

    multicollinearity: Dict[str, Dict[str, Optional[float]]] = {fk: {} for fk in feature_keys}
    for f1 in feature_keys:
        for f2 in feature_keys:
            pairs = [
                (float(r[f1]), float(r[f2]))
                for r in primary_rows
                if r[f1] is not None and r[f2] is not None
            ]
            rho, _ = spearman_corr([p[0] for p in pairs], [p[1] for p in pairs])
            multicollinearity[f1][f2] = rho

    summary_payload = {
        "dataset": dataset_key,
        "rq1_1_capability": model_summaries,
        "rq1_2_complexity_vs_quality_9b": complexity_corr,
        "rq1_2_feature_multicollinearity": multicollinearity,
    }
    json_path = reports_dir / "rq1_summary.json"
    json_path.write_text(json.dumps(summary_payload, ensure_ascii=False, indent=2), encoding="utf-8")

    # Render clean Markdown report ready for IEEE paper Section V/VI
    md: List[str] = [
        f"# Kết quả Phân tích Thực nghiệm ({dataset_key})",
        "",
        "## 1. Hồ sơ Năng lực 5 Chiều & Độ nhạy Good IR (RQ1.1)",
        "",
        "| Mô hình | N | Q1 (%) | Q2 (%) | Q3 (Mean) | Q4 Clarity | Q5 (Mean) | Good IR ≥4 (%) | Uncertain (%) |",
        "| :--- | :-: | :-: | :-: | :-: | :-: | :-: | :-: | :-: |",
    ]
    for alias, s in model_summaries.items():
        g4 = round(s["good_ir_sensitivity"]["threshold_4"]["rate"] * 100, 1)
        md.append(
            f"| `{alias}` | {s['n_processes']} | {round(s['q1_pass_rate']*100,1)}% | {round(s['q2_pass_rate']*100,1)}% | "
            f"{s['q3_mean']} | {s['q4_clarity_mean']} | {s['q5_mean']} | {g4}% | {round(s['uncertain_rate']*100,1)}% |"
        )

    md.extend(
        [
            "",
            "## 2. Tương quan Độ phức tạp (F1–F6) vs Chất lượng 9B (RQ1.2)",
            "",
            "| Đặc trưng | Q3 Spearman ρ (n) | Q3 95% CI | Q5 Spearman ρ (n) | Q5 95% CI |",
            "| :-: | :-: | :-: | :-: | :-: |",
        ]
    )
    for fk in feature_keys:
        c3 = complexity_corr[fk]["q3"]
        c5 = complexity_corr[fk]["q5"]
        md.append(
            f"| **{fk}** | {c3['spearman_rho']} (n={c3['n']}) | {c3['ci95']} | {c5['spearman_rho']} (n={c5['n']}) | {c5['ci95']} |"
        )

    md.extend(
        [
            "",
            "## 3. Phân bố Lỗi Nghiêm trọng CE1–CE8 (RQ1.3)",
            "",
            "| Mã lỗi | `qwen3.5-9b` | `qwen3.5-27b` |",
            "| :-: | :-: | :-: |",
        ]
    )
    c9 = (model_summaries.get("qwen3.5-9b") or {}).get("critical_error_counts", {})
    c27 = (model_summaries.get("qwen3.5-27b") or {}).get("critical_error_counts", {})
    for i in range(1, 9):
        code = f"CE{i}"
        md.append(f"| **{code}** | {c9.get(code, 0)} | {c27.get(code, 0)} |")

    md_path = reports_dir / "rq1_summary.md"
    md_path.write_text("\n".join(md) + "\n", encoding="utf-8")
    print(f"Analysis complete! Reports written to:\n  - {csv_path}\n  - {json_path}\n  - {md_path}")
    return md_path


def main() -> None:
    parser = argparse.ArgumentParser(description="Analyze locked blind evaluation results for RQ1.1–RQ1.3.")
    parser.add_argument("--dataset", default="pilot_pet", choices=["pilot_pet", "main_study"])
    args = parser.parse_args()
    analyze_dataset(args.dataset)


if __name__ == "__main__":
    main()
