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
    xs: List[float], ys: List[float], n_boot: int = 2000, seed: int = 42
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


def is_good_ir(row: Dict[str, Any], q3_min: int = 4, q5_min: int = 4) -> bool:
    """Evaluate Good IR criterion synchronized with configs/experiment_config.json."""
    return (
        bool(row.get("q1"))
        and bool(row.get("q2"))
        and (row.get("q3") or 0) >= q3_min
        and (row.get("q5") or 0) >= q5_min
        and not bool(row.get("has_ce"))
    )


def mcnemar_exact_pvalue(b: int, c: int) -> float:
    """Exact two-sided McNemar test p-value via binomial distribution on discordant pairs."""
    n = b + c
    if n == 0:
        return 1.0
    k = min(b, c)
    tail = sum(math.comb(n, i) for i in range(k + 1)) / (2 ** n)
    return round(min(1.0, 2.0 * tail), 4)


def wilson_ci_95(k: int, n: int) -> List[float]:
    """95% Wilson score confidence interval for a binomial proportion k/n."""
    if n <= 0:
        return [0.0, 0.0]
    z = 1.959963984540054
    p = k / n
    z2 = z * z
    denom = 1.0 + z2 / n
    center = (p + z2 / (2.0 * n)) / denom
    half = (z / denom) * math.sqrt((p * (1.0 - p) + z2 / (4.0 * n)) / n)
    return [round(max(0.0, center - half), 4), round(min(1.0, center + half), 4)]


def cohen_kappa(y1: List[int], y2: List[int]) -> Optional[float]:
    """Unweighted Cohen's kappa for nominal/binary labels."""
    n = len(y1)
    if n == 0 or len(y2) != n:
        return None
    cats = sorted(set(y1) | set(y2))
    po = sum(1 for a, b in zip(y1, y2) if a == b) / n
    pe = sum((y1.count(c) / n) * (y2.count(c) / n) for c in cats)
    if abs(1.0 - pe) < 1e-12:
        return 1.0 if abs(1.0 - po) < 1e-12 else 0.0
    return round((po - pe) / (1.0 - pe), 4)


def quadratic_weighted_kappa(
    y1: List[int], y2: List[int], min_val: int = 1, max_val: int = 5
) -> Optional[float]:
    """Quadratic weighted Cohen's kappa for ordinal scales (e.g., 1-5 rubric)."""
    n = len(y1)
    if n == 0 or len(y2) != n:
        return None
    k = max_val - min_val + 1
    obs = [[0] * k for _ in range(k)]
    for a, b in zip(y1, y2):
        obs[int(a) - min_val][int(b) - min_val] += 1
    row_s = [sum(r) for r in obs]
    col_s = [sum(obs[i][j] for i in range(k)) for j in range(k)]
    num = 0.0
    den = 0.0
    for i in range(k):
        for j in range(k):
            w = ((i - j) ** 2) / ((k - 1) ** 2)
            exp = (row_s[i] * col_s[j]) / n
            num += w * obs[i][j]
            den += w * exp
    if den < 1e-12:
        return 1.0 if num < 1e-12 else 0.0
    return round(1.0 - num / den, 4)


def _extract_stability_view(rec: Dict[str, Any], q3_min: int = 4, q5_min: int = 4) -> Dict[str, Any]:
    auto = rec.get("auto_checks") or {}
    jo = rec.get("judge_output") or {}
    q1 = bool((auto.get("q1_validity") or {}).get("passed"))
    q2 = bool((auto.get("q2_syntactic") or {}).get("passed"))
    q3 = int((jo.get("q3_semantic") or {}).get("overall") or 0)
    q5 = int((jo.get("q5_behavioral_fidelity") or {}).get("overall") or 0)
    ces = sorted({e.get("code") for e in (jo.get("critical_errors") or []) if isinstance(e, dict) and e.get("code")})
    unc = len(jo.get("uncertain_cases") or []) > 0
    good = q1 and q2 and q3 >= q3_min and q5 >= q5_min and len(ces) == 0
    return {
        "q3": q3,
        "q5": q5,
        "good": int(good),
        "confirmed": int(good and not unc),
        "uncertain": int(unc),
        "ces": set(ces),
    }


def _compare_stability_pair(a_list: List[Dict[str, Any]], b_list: List[Dict[str, Any]]) -> Dict[str, Any]:
    n = len(a_list)
    q3_a, q3_b = [x["q3"] for x in a_list], [x["q3"] for x in b_list]
    q5_a, q5_b = [x["q5"] for x in a_list], [x["q5"] for x in b_list]
    g_a, g_b = [x["good"] for x in a_list], [x["good"] for x in b_list]
    c_a, c_b = [x["confirmed"] for x in a_list], [x["confirmed"] for x in b_list]
    u_a, u_b = [x["uncertain"] for x in a_list], [x["uncertain"] for x in b_list]

    tp = fp = fn = 0
    for x, y in zip(a_list, b_list):
        for code in [f"CE{i}" for i in range(1, 9)]:
            in_a, in_b = code in x["ces"], code in y["ces"]
            if in_a and in_b:
                tp += 1
            elif in_b and not in_a:
                fp += 1
            elif in_a and not in_b:
                fn += 1
    ce_f1 = round(2 * tp / (2 * tp + fp + fn), 4) if (2 * tp + fp + fn) else 1.0
    return {
        "n_blind_samples": n,
        "good_ir": {
            "exact_agreement": round(sum(a == b for a, b in zip(g_a, g_b)) / n, 4) if n else 0.0,
            "cohen_kappa": cohen_kappa(g_a, g_b),
        },
        "confirmed_good_ir": {
            "exact_agreement": round(sum(a == b for a, b in zip(c_a, c_b)) / n, 4) if n else 0.0,
            "cohen_kappa": cohen_kappa(c_a, c_b),
        },
        "uncertain_flag": {
            "exact_agreement": round(sum(a == b for a, b in zip(u_a, u_b)) / n, 4) if n else 0.0,
            "cohen_kappa": cohen_kappa(u_a, u_b),
        },
        "q3_semantic": {
            "exact_agreement": round(sum(a == b for a, b in zip(q3_a, q3_b)) / n, 4) if n else 0.0,
            "within_1_agreement": round(sum(abs(a - b) <= 1 for a, b in zip(q3_a, q3_b)) / n, 4) if n else 0.0,
            "mae": round(sum(abs(a - b) for a, b in zip(q3_a, q3_b)) / n, 4) if n else 0.0,
            "quadratic_weighted_kappa": quadratic_weighted_kappa(q3_a, q3_b),
        },
        "q5_behavioral": {
            "exact_agreement": round(sum(a == b for a, b in zip(q5_a, q5_b)) / n, 4) if n else 0.0,
            "within_1_agreement": round(sum(abs(a - b) <= 1 for a, b in zip(q5_a, q5_b)) / n, 4) if n else 0.0,
            "mae": round(sum(abs(a - b) for a, b in zip(q5_a, q5_b)) / n, 4) if n else 0.0,
            "quadratic_weighted_kappa": quadratic_weighted_kappa(q5_a, q5_b),
        },
        "ce_codes_micro_f1": ce_f1,
    }


def analyze_judge_stability(
    eval_root: Path, locked_records: List[Dict[str, Any]], q3_min: int = 4, q5_min: int = 4
) -> Optional[Dict[str, Any]]:
    stab_dir = eval_root / "stability_runs"
    if not stab_dir.exists():
        return None
    rep1_files = sorted(stab_dir.glob("BLIND_*_rep1.json"))
    if not rep1_files:
        return None

    locked_by_bid = {r["blind_sample_id"]: r for r in locked_records}
    v0, v1, v2 = [], [], []
    for p1 in rep1_files:
        bid = p1.name.rsplit("_rep1.json", 1)[0]
        p2 = stab_dir / f"{bid}_rep2.json"
        if not p2.exists() or bid not in locked_by_bid:
            continue
        r1 = json.loads(p1.read_text(encoding="utf-8"))
        r2 = json.loads(p2.read_text(encoding="utf-8"))
        if not (r1.get("api_ok") and r1.get("judge_output") and r2.get("api_ok") and r2.get("judge_output")):
            continue
        v0.append(_extract_stability_view(locked_by_bid[bid], q3_min, q5_min))
        v1.append(_extract_stability_view(r1, q3_min, q5_min))
        v2.append(_extract_stability_view(r2, q3_min, q5_min))

    if not v1:
        return None
    return {
        "n_blind_samples": len(v1),
        "n_documents": len(v1) // 2,
        "rep1_vs_rep2_same_session": _compare_stability_pair(v1, v2),
        "locked_vs_rep1_cross_session": _compare_stability_pair(v0, v1),
        "locked_vs_rep2_cross_session": _compare_stability_pair(v0, v2),
    }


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
                "F3": feats.get("F3_num_gateways_merged", feats.get("F3_num_gateways_xor_and")),
                "F3_mentions": feats.get("F3_num_gateways_mentions", feats.get("F3_num_gateways_xor_and")),
                "F3_xor": feats.get("F3_num_xor_merged", feats.get("F3_num_xor")),
                "F3_and": feats.get("F3_num_and_merged", feats.get("F3_num_and")),
                "F4": feats.get("F4_num_unique_roles"),
                "F5": 1 if feats.get("F5_has_loop_cue") else 0,
                "F6": feats.get("F6_num_flow_relations"),
            }
        )

    # Save tidy CSV for reviewers
    csv_path = reports_dir / "evaluation_scores_table.csv"
    fieldnames = [
        "process_id", "model_alias", "q1", "q2", "q3", "s1", "s2", "s3", "s4", "s5",
        "q4_clarity", "q5", "has_ce", "has_uncertain", "F1", "F2", "F3", "F3_mentions", "F4", "F5", "F6",
    ]
    with csv_path.open("w", encoding="utf-8", newline="") as f:
        w = csv.DictWriter(f, fieldnames=fieldnames)
        w.writeheader()
        for r in rows:
            w.writerow({k: r.get(k) for k in fieldnames})

    # --- RQ1.1: Model capability summary & sensitivity ---
    eval_cfg = config["evaluation_thresholds"]
    q3_min_default = int(eval_cfg.get("good_ir_q3_min", 4))
    q5_min_default = int(eval_cfg.get("good_ir_q5_min", 4))
    thresholds = eval_cfg["sensitivity_thresholds"]

    # Fixed PET-gold construct document sets (identical paired denominator across models)
    aliases = sorted({r["model_alias"] for r in rows})
    by_pm: Dict[Tuple[str, str], Dict[str, Any]] = {
        (r["process_id"], r["model_alias"]): r for r in rows
    }
    pet_gold_construct_pids: Dict[str, List[str]] = {
        "sequential": sorted(docs_by_pid.keys()),
        "xor": sorted(
            pid for pid, d in docs_by_pid.items()
            if ((d.get("complexity_features") or {}).get("F3_num_xor") or 0) > 0
        ),
        "and": sorted(
            pid for pid, d in docs_by_pid.items()
            if ((d.get("complexity_features") or {}).get("F3_num_and") or 0) > 0
        ),
        "loop": sorted(
            pid for pid, d in docs_by_pid.items()
            if bool((d.get("complexity_features") or {}).get("F5_has_loop_cue"))
        ),
        "multi_role": sorted(
            pid for pid, d in docs_by_pid.items()
            if ((d.get("complexity_features") or {}).get("F4_num_unique_roles") or 0) > 1
        ),
    }

    model_summaries: Dict[str, Any] = {}
    for alias in aliases:
        sub = [r for r in rows if r["model_alias"] == alias]
        n = len(sub)
        good_ir_sens = {}
        for th in thresholds:
            cnt = sum(1 for r in sub if is_good_ir(r, q3_min=th, q5_min=min(th, q5_min_default)))
            good_ir_sens[f"threshold_{th}"] = {"count": cnt, "rate": round(cnt / n, 4) if n else 0.0}

        good_default = [r for r in sub if is_good_ir(r, q3_min=q3_min_default, q5_min=q5_min_default)]
        good_excl_unc = [r for r in good_default if not r["has_uncertain"]]

        # Per-construct breakdown on fixed PET-gold paired document sets
        construct_stats: Dict[str, Any] = {}
        for cname, gold_pids in pet_gold_construct_pids.items():
            paired_pids = [
                pid for pid in gold_pids
                if all(
                    (pid, a) in by_pm
                    and isinstance((by_pm[(pid, a)]["constructs"].get(cname) or {}).get("score"), (int, float))
                    for a in aliases
                )
            ]
            cscores = [
                by_pm[(pid, alias)]["constructs"][cname]["score"]
                for pid in paired_pids
            ]
            construct_stats[cname] = {
                "n_pet_gold": len(gold_pids),
                "n_paired": len(paired_pids),
                "mean_score": _mean(cscores),
            }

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
            "good_ir_ci95": wilson_ci_95(len(good_default), n),
            "confirmed_good_ir": {
                "count": len(good_excl_unc),
                "rate": round(len(good_excl_unc) / n, 4) if n else 0.0,
                "ci95": wilson_ci_95(len(good_excl_unc), n),
            },
            "good_ir_excluding_uncertain": {
                "count": len(good_excl_unc),
                "rate": round(len(good_excl_unc) / n, 4) if n else 0.0,
                "ci95": wilson_ci_95(len(good_excl_unc), n),
            },
            "construct_profile": construct_stats,
            "critical_error_counts": {f"CE{i}": ce_counter.get(f"CE{i}", 0) for i in range(1, 9)},
        }

    # --- Paired 2x2 comparison & exact McNemar test (9B vs 27B) ---
    def _paired_2x2_for_pids(pids: List[str], require_confirmed: bool = False) -> Dict[str, Any]:
        if "qwen3.5-9b" not in aliases or "qwen3.5-27b" not in aliases:
            return {}
        both_good = only_27b = only_9b = both_fail = 0
        for pid in pids:
            if (pid, "qwen3.5-9b") not in by_pm or (pid, "qwen3.5-27b") not in by_pm:
                continue
            r9 = by_pm[(pid, "qwen3.5-9b")]
            r27 = by_pm[(pid, "qwen3.5-27b")]
            g9 = is_good_ir(r9, q3_min_default, q5_min_default) and (not require_confirmed or not r9["has_uncertain"])
            g27 = is_good_ir(r27, q3_min_default, q5_min_default) and (not require_confirmed or not r27["has_uncertain"])
            if g9 and g27:
                both_good += 1
            elif g27 and not g9:
                only_27b += 1
            elif g9 and not g27:
                only_9b += 1
            else:
                both_fail += 1
        return {
            "both_good": both_good,
            "only_27b_good": only_27b,
            "only_9b_good": only_9b,
            "both_fail": both_fail,
            "mcnemar_exact_two_sided_p": mcnemar_exact_pvalue(only_27b, only_9b),
        }

    all_pids = sorted(docs_by_pid.keys())
    paired_2x2 = _paired_2x2_for_pids(all_pids, require_confirmed=False)
    paired_2x2_confirmed = _paired_2x2_for_pids(all_pids, require_confirmed=True)

    # --- Exploratory complexity slices (merged F3, F1, sensitivity F1, OR union) ---
    def _slice_stats(pids: List[str]) -> Dict[str, Any]:
        n_s = len(pids)
        out: Dict[str, Any] = {"n": n_s}
        for a in aliases:
            recs_s = [by_pm[(pid, a)] for pid in pids if (pid, a) in by_pm]
            g_cnt = sum(1 for r in recs_s if is_good_ir(r, q3_min_default, q5_min_default))
            c_cnt = sum(1 for r in recs_s if is_good_ir(r, q3_min_default, q5_min_default) and not r["has_uncertain"])
            out[a] = {
                "good_count": g_cnt,
                "good_rate": round(g_cnt / n_s, 4) if n_s else 0.0,
                "good_ci95": wilson_ci_95(g_cnt, n_s),
                "confirmed_count": c_cnt,
                "confirmed_rate": round(c_cnt / n_s, 4) if n_s else 0.0,
                "confirmed_ci95": wilson_ci_95(c_cnt, n_s),
                "q3_mean": _mean([r["q3"] for r in recs_s if isinstance(r["q3"], (int, float))]),
                "q5_mean": _mean([r["q5"] for r in recs_s if isinstance(r["q5"], (int, float))]),
            }
        out["paired_2x2"] = _paired_2x2_for_pids(pids, require_confirmed=False)
        out["paired_2x2_confirmed"] = _paired_2x2_for_pids(pids, require_confirmed=True)
        return out

    def _f3m(d: Dict[str, Any]) -> int:
        cf = d.get("complexity_features") or {}
        return int(cf.get("F3_num_gateways_merged", cf.get("F3_num_gateways_xor_and") or 0))

    def _f3raw(d: Dict[str, Any]) -> int:
        cf = d.get("complexity_features") or {}
        return int(cf.get("F3_num_gateways_mentions", cf.get("F3_num_gateways_xor_and") or 0))

    def _f1(d: Dict[str, Any]) -> int:
        cf = d.get("complexity_features") or {}
        return int(cf.get("F1_text_length_words") or 0)

    threshold_slices = {
        "F3_merged_eq_0": _slice_stats([pid for pid in all_pids if _f3m(docs_by_pid[pid]) == 0]),
        "F3_merged_eq_1": _slice_stats([pid for pid in all_pids if _f3m(docs_by_pid[pid]) == 1]),
        "F3_merged_le_1": _slice_stats([pid for pid in all_pids if _f3m(docs_by_pid[pid]) <= 1]),
        "F3_merged_eq_2": _slice_stats([pid for pid in all_pids if _f3m(docs_by_pid[pid]) == 2]),
        "F3_merged_ge_2": _slice_stats([pid for pid in all_pids if _f3m(docs_by_pid[pid]) >= 2]),
        "F3_merged_ge_3": _slice_stats([pid for pid in all_pids if _f3m(docs_by_pid[pid]) >= 3]),
        "F1_le_80": _slice_stats([pid for pid in all_pids if _f1(docs_by_pid[pid]) <= 80]),
        "F1_81_to_160": _slice_stats([pid for pid in all_pids if 81 <= _f1(docs_by_pid[pid]) <= 160]),
        "F1_gt_160": _slice_stats([pid for pid in all_pids if _f1(docs_by_pid[pid]) > 160]),
        "F1_sens_le_70": _slice_stats([pid for pid in all_pids if _f1(docs_by_pid[pid]) <= 70]),
        "F1_sens_le_90": _slice_stats([pid for pid in all_pids if _f1(docs_by_pid[pid]) <= 90]),
        "F1_sens_le_100": _slice_stats([pid for pid in all_pids if _f1(docs_by_pid[pid]) <= 100]),
        "OR_F3m_le_1_or_F1_le_80": _slice_stats([pid for pid in all_pids if _f3m(docs_by_pid[pid]) <= 1 or _f1(docs_by_pid[pid]) <= 80]),
        "F3_mentions_le_1": _slice_stats([pid for pid in all_pids if _f3raw(docs_by_pid[pid]) <= 1]),
        "F3_mentions_2_to_3": _slice_stats([pid for pid in all_pids if 2 <= _f3raw(docs_by_pid[pid]) <= 3]),
        "F3_mentions_ge_4": _slice_stats([pid for pid in all_pids if _f3raw(docs_by_pid[pid]) >= 4]),
    }

    # --- RQ1.2: Spearman complexity-quality correlation (both 9B & 27B) & F1–F6 multicollinearity ---
    feature_keys = ["F1", "F2", "F3", "F4", "F5", "F6"]
    corr_feature_keys = ["F1", "F2", "F3", "F3_mentions", "F4", "F5", "F6"]

    def _compute_corr_for_alias(target_alias: str) -> Dict[str, Any]:
        sub_rows = [r for r in rows if r["model_alias"] == target_alias]
        out_corr: Dict[str, Any] = {}
        for fk in corr_feature_keys:
            out_corr[fk] = {}
            for target in ["q3", "q5"]:
                pairs = [
                    (float(r[fk]), float(r[target]))
                    for r in sub_rows
                    if r[fk] is not None and isinstance(r[target], (int, float))
                ]
                xs = [p[0] for p in pairs]
                ys = [p[1] for p in pairs]
                rho, pval = spearman_corr(xs, ys)
                ci_lo, ci_hi = bootstrap_spearman_ci(xs, ys)
                out_corr[fk][target] = {
                    "n": len(pairs),
                    "spearman_rho": rho,
                    "p_approx": pval,
                    "ci95": [ci_lo, ci_hi],
                }
        return out_corr

    complexity_corr = _compute_corr_for_alias("qwen3.5-9b")
    complexity_corr_27b = _compute_corr_for_alias("qwen3.5-27b")
    primary_rows = [r for r in rows if r["model_alias"] == "qwen3.5-9b"]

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

    judge_stability = analyze_judge_stability(eval_root, locked_records, q3_min_default, q5_min_default)

    summary_payload = {
        "dataset": dataset_key,
        "rq1_1_capability": model_summaries,
        "rq1_1_paired_2x2": paired_2x2,
        "rq1_1_paired_2x2_confirmed": paired_2x2_confirmed,
        "rq1_2_threshold_slices": threshold_slices,
        "rq1_2_complexity_vs_quality_9b": complexity_corr,
        "rq1_2_complexity_vs_quality_27b": complexity_corr_27b,
        "rq1_2_feature_multicollinearity": multicollinearity,
        "judge_internal_stability": judge_stability,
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
