from __future__ import annotations

import argparse
import html
import json
import subprocess
from collections import Counter
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional, Tuple

from src.analyze_results import bootstrap_spearman_ci, spearman_corr
from src.config_loader import PROJECT_ROOT, load_experiment_config
from src.run_blind_judge import verify_lock_integrity
from src.run_generation import load_jsonl

CHROME_BIN = "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome"

CE_META = [
    ("CE1", "Thiếu hoạt động bắt buộc", "Ngữ nghĩa"),
    ("CE2", "Sai thứ tự hoạt động", "Ngữ nghĩa / Hành vi"),
    ("CE3", "Sai cấu trúc rẽ nhánh XOR", "Ngữ nghĩa / Hành vi"),
    ("CE4", "Sai cấu trúc song song AND", "Ngữ nghĩa / Hành vi"),
    ("CE5", "Thiếu điều kiện quan trọng", "Ngữ nghĩa"),
    ("CE6", "Sai điều kiện lặp hoặc thoát lặp", "Hành vi"),
    ("CE7", "Sai hành vi kết thúc quy trình", "Hành vi"),
    ("CE8", "Sai vai trò làm thay đổi nghiệp vụ", "Ngữ nghĩa"),
]

FEATURE_META = [
    ("F1", "Độ dài văn bản (số từ)", "F1_text_length_words"),
    ("F2", "Số hoạt động (PET gold)", "F2_num_activities"),
    ("F3", "Số cổng XOR / AND", "F3_num_gateways_xor_and"),
    ("F4", "Số vai trò riêng biệt", "F4_num_unique_roles"),
    ("F5", "Tín hiệu vòng lặp (0/1)", "F5_has_loop_cue"),
    ("F6", "Số quan hệ luồng (PET gold)", "F6_num_flow_relations"),
]

CONSTRUCT_META = [
    ("multi_role", "Đa vai trò (Multi-role)"),
    ("sequential", "Tuần tự (Sequential)"),
    ("xor", "Rẽ nhánh (XOR)"),
    ("loop", "Vòng lặp (Loop)"),
    ("and", "Song song (AND)"),
]


def _is_good_ir(s: Dict[str, Any], threshold: int = 4) -> bool:
    return bool(
        s.get("q1")
        and s.get("q2")
        and (s.get("q3") or 0) >= threshold
        and len(s.get("critical_errors") or []) == 0
    )


def _fmt_num(v: Optional[float], digits: int = 2) -> str:
    if v is None:
        return "—"
    return f"{v:.{digits}f}"


def _fmt_delta(a: Optional[float], b: Optional[float], digits: int = 2) -> str:
    if a is None or b is None:
        return "—"
    d = a - b
    sign = "+" if d > 0 else ""
    return f"{sign}{d:.{digits}f}"


def _fmt_rho(rho: Optional[float], ci: List[Optional[float]]) -> str:
    if rho is None:
        return '<span class="muted">—</span>'
    cls = "corr-strong" if rho <= -0.60 else ("corr-med" if rho <= -0.35 else "corr-weak")
    ci_txt = f"[{ci[0]:.2f}, {ci[1]:.2f}]" if ci and ci[0] is not None and ci[1] is not None else ""
    return f'<span class="{cls}">{rho:+.3f}</span><br><span class="ci">{ci_txt}</span>'


def _score_pill(val: Optional[int]) -> str:
    if val is None:
        return '<span class="pill pill-na">—</span>'
    if val >= 4:
        return f'<span class="pill pill-hi">{val}</span>'
    if val == 3:
        return f'<span class="pill pill-mid">{val}</span>'
    return f'<span class="pill pill-lo">{val}</span>'


def _bool_mark(ok: bool) -> str:
    return '<span class="ok-mark">Đ</span>' if ok else '<span class="fail-mark">L</span>'


def _bar_pair_svg(val_9b: Optional[float], val_27b: Optional[float], max_val: float = 5.0, width: int = 140) -> str:
    w9 = max(0.0, min(width, ((val_9b or 0.0) / max_val) * width))
    w27 = max(0.0, min(width, ((val_27b or 0.0) / max_val) * width))
    return (
        f'<svg width="{width + 4}" height="22" viewBox="0 0 {width + 4} 22" xmlns="http://www.w3.org/2000/svg">'
        f'<rect x="0" y="2" width="{width}" height="7.5" rx="2" fill="#EEF2F6"/>'
        f'<rect x="0" y="2" width="{w9:.1f}" height="7.5" rx="2" fill="#2563EB"/>'
        f'<rect x="0" y="12.5" width="{width}" height="7.5" rx="2" fill="#EEF2F6"/>'
        f'<rect x="0" y="12.5" width="{w27:.1f}" height="7.5" rx="2" fill="#0F766E"/>'
        f"</svg>"
    )


def _err_bar_svg(c9: int, c27: int, max_val: int, width: int = 120) -> str:
    mv = max(1, max_val)
    w9 = (c9 / mv) * width
    w27 = (c27 / mv) * width
    return (
        f'<svg width="{width + 4}" height="20" viewBox="0 0 {width + 4} 20" xmlns="http://www.w3.org/2000/svg">'
        f'<rect x="0" y="2" width="{width}" height="6.5" rx="2" fill="#F1F5F9"/>'
        f'<rect x="0" y="2" width="{w9:.1f}" height="6.5" rx="2" fill="#DC2626"/>'
        f'<rect x="0" y="11" width="{width}" height="6.5" rx="2" fill="#F1F5F9"/>'
        f'<rect x="0" y="11" width="{w27:.1f}" height="6.5" rx="2" fill="#64748B"/>'
        f"</svg>"
    )


def _bucket_rows(
    audit_rows: List[Dict[str, Any]],
    group_label: str,
    specs: List[Tuple[str, Callable[[Dict[str, Any]], bool]]],
) -> str:
    out: List[str] = []
    for idx, (bname, pred) in enumerate(specs):
        sub = [r for r in audit_rows if pred(r["complexity_features"])]
        n = len(sub)
        if n == 0:
            continue
        q3_9 = sum(r["locked_scores_9b"]["q3"] for r in sub) / n
        q5_9 = sum(r["locked_scores_9b"]["q5"] for r in sub) / n
        g9 = sum(1 for r in sub if _is_good_ir(r["locked_scores_9b"]))
        q3_27 = sum(r["locked_scores_27b"]["q3"] for r in sub) / n
        q5_27 = sum(r["locked_scores_27b"]["q5"] for r in sub) / n
        g27 = sum(1 for r in sub if _is_good_ir(r["locked_scores_27b"]))

        r9_pct = g9 / n * 100
        r27_pct = g27 / n * 100
        if r9_pct >= 65:
            row_cls = ' class="z-ok"'
        elif r9_pct <= 15 and r27_pct <= 20:
            row_cls = ' class="z-hard"'
        else:
            row_cls = ' class="z-mid"'

        grp_cell = f'<td rowspan="{len(specs)}" class="grp-cell"><strong>{html.escape(group_label)}</strong></td>' if idx == 0 else ""
        out.append(
            f"<tr{row_cls}>"
            f"{grp_cell}"
            f"<td>{html.escape(bname)}</td>"
            f'<td class="num"><strong>{n}</strong></td>'
            f'<td class="num b9">{q3_9:.2f}</td>'
            f'<td class="num b9">{q5_9:.2f}</td>'
            f'<td class="num b9"><strong>{r9_pct:.0f}%</strong> <span class="muted">({g9}/{n})</span></td>'
            f'<td class="num b27">{q3_27:.2f}</td>'
            f'<td class="num b27">{q5_27:.2f}</td>'
            f'<td class="num b27"><strong>{r27_pct:.0f}%</strong> <span class="muted">({g27}/{n})</span></td>'
            f"</tr>"
        )
    return "".join(out)


def _render_doc_matrix_rows(rows: List[Dict[str, Any]]) -> str:
    out: List[str] = []
    for r in rows:
        f = r["complexity_features"]
        ls9, ls27 = r["locked_scores_9b"], r["locked_scores_27b"]
        g9 = _is_good_ir(ls9)
        g27 = _is_good_ir(ls27)
        if g9 and g27:
            zone = '<span class="zone zone-ok">9B &amp; 27B đạt</span>'
            row_cls = ' class="z-ok"'
        elif g9 and not g27:
            zone = '<span class="zone zone-ok">Chỉ 9B đạt</span>'
            row_cls = ' class="z-ok"'
        elif not g9 and g27:
            zone = '<span class="zone zone-mid">Chỉ 27B đạt</span>'
            row_cls = ' class="z-mid"'
        else:
            zone = '<span class="zone zone-hard">Cần kiểm tra</span>'
            row_cls = ' class="z-hard"'

        e9 = ", ".join(e.get("code", "") for e in ls9["critical_errors"]) or "—"
        e27 = ", ".join(e.get("code", "") for e in ls27["critical_errors"]) or "—"
        out.append(
            f"<tr{row_cls}>"
            f'<td><strong>{html.escape(r["process_id"])}</strong></td>'
            f'<td class="num">{f.get("F1_text_length_words")}</td>'
            f'<td class="num">{f.get("F2_num_activities")}</td>'
            f'<td class="num">{f.get("F3_num_gateways_xor_and")}</td>'
            f'<td class="num">{f.get("F6_num_flow_relations")}</td>'
            f'<td class="center">{_bool_mark(bool(ls9["q1"]))}/{_bool_mark(bool(ls9["q2"]))}</td>'
            f'<td class="center">{_score_pill(ls9["q3"])} {_score_pill(ls9["q5"])}</td>'
            f'<td class="ce-cell">{html.escape(e9)}</td>'
            f'<td class="center">{_bool_mark(bool(ls27["q1"]))}/{_bool_mark(bool(ls27["q2"]))}</td>'
            f'<td class="center">{_score_pill(ls27["q3"])} {_score_pill(ls27["q5"])}</td>'
            f'<td class="ce-cell">{html.escape(e27)}</td>'
            f"<td>{zone}</td>"
            f"</tr>"
        )
    return "".join(out)


def build_report_html(dataset_key: str) -> str:
    config = load_experiment_config()
    locked_records = verify_lock_integrity(dataset_key)

    root = PROJECT_ROOT / "results" / dataset_key
    sha_meta = json.loads((root / "blind_eval" / "locked_blind_scores.sha256").read_text(encoding="utf-8"))
    summary = json.loads((root / "reports" / "rq1_summary.json").read_text(encoding="utf-8"))
    audit_rows = json.loads((root / "diff_audit" / "unblinded_diff_audit.json").read_text(encoding="utf-8"))
    sealed_map = json.loads((root / "blind_eval" / "sealed_blind_mapping.json").read_text(encoding="utf-8"))
    docs_by_pid = {
        d["process_id"]: d
        for d in load_jsonl(PROJECT_ROOT / config["datasets"][dataset_key]["processed_file"])
    }

    c9 = sum(float((json.loads(p.read_text(encoding="utf-8")).get("usage") or {}).get("cost") or 0) for p in (root / "generations" / "qwen3.5-9b").glob("*.json"))
    c27 = sum(float((json.loads(p.read_text(encoding="utf-8")).get("usage") or {}).get("cost") or 0) for p in (root / "generations" / "qwen3.5-27b").glob("*.json"))
    cj = sum(float((json.loads(p.read_text(encoding="utf-8")).get("usage") or {}).get("cost") or 0) for p in (root / "blind_eval" / "blind_scores").glob("*.json"))
    total_cost = c9 + c27 + cj

    s9 = summary["rq1_1_capability"]["qwen3.5-9b"]
    s27 = summary["rq1_1_capability"]["qwen3.5-27b"]
    n_docs = s9["n_processes"]

    # Spearman for BOTH 9B and 27B
    rows_by_model: Dict[str, List[Dict[str, Any]]] = {"qwen3.5-9b": [], "qwen3.5-27b": []}
    for rec in locked_records:
        info = sealed_map[rec["blind_sample_id"]]
        alias = info["model_alias"]
        pid = info["process_id"]
        feats = docs_by_pid.get(pid, {}).get("complexity_features") or {}
        jo = rec.get("judge_output") or {}
        rows_by_model[alias].append(
            {
                "process_id": pid,
                "q3": (jo.get("q3_semantic") or {}).get("overall"),
                "q5": (jo.get("q5_behavioral_fidelity") or {}).get("overall"),
                "feats": feats,
            }
        )

    corr_both: Dict[str, Dict[str, Dict[str, Any]]] = {}
    for code, label, fkey in FEATURE_META:
        corr_both[code] = {}
        for alias in ["qwen3.5-9b", "qwen3.5-27b"]:
            corr_both[code][alias] = {}
            for target in ["q3", "q5"]:
                pairs = []
                for r in rows_by_model[alias]:
                    raw_f = r["feats"].get(fkey)
                    if raw_f is None or not isinstance(r[target], (int, float)):
                        continue
                    fv = 1.0 if raw_f is True else (0.0 if raw_f is False else float(raw_f))
                    pairs.append((fv, float(r[target])))
                xs, ys = [p[0] for p in pairs], [p[1] for p in pairs]
                rho, pval = spearman_corr(xs, ys)
                ci = list(bootstrap_spearman_ci(xs, ys))
                corr_both[code][alias][target] = {"rho": rho, "p": pval, "ci": ci, "n": len(pairs)}

    # Sort all docs simple -> complex (F3 gateways, F2 activities, F1 words)
    audit_sorted = sorted(
        audit_rows,
        key=lambda r: (
            r["complexity_features"].get("F3_num_gateways_xor_and", 0),
            r["complexity_features"].get("F2_num_activities", 0),
            r["complexity_features"].get("F1_text_length_words", 0),
        ),
    )

    # Error counts
    ce_inst_9, ce_docs_9 = Counter(), Counter()
    ce_inst_27, ce_docs_27 = Counter(), Counter()
    for r in audit_rows:
        e9 = [e.get("code") for e in r["locked_scores_9b"]["critical_errors"] if e.get("code")]
        e27 = [e.get("code") for e in r["locked_scores_27b"]["critical_errors"] if e.get("code")]
        for c in e9:
            ce_inst_9[c] += 1
        for c in set(e9):
            ce_docs_9[c] += 1
        for c in e27:
            ce_inst_27[c] += 1
        for c in set(e27):
            ce_docs_27[c] += 1
    max_ce = max([1] + list(ce_inst_9.values()) + list(ce_inst_27.values()))

    # 2x2 Good IR outcomes
    both_good = sum(1 for r in audit_rows if _is_good_ir(r["locked_scores_9b"]) and _is_good_ir(r["locked_scores_27b"]))
    only_27 = sum(1 for r in audit_rows if not _is_good_ir(r["locked_scores_9b"]) and _is_good_ir(r["locked_scores_27b"]))
    only_9 = sum(1 for r in audit_rows if _is_good_ir(r["locked_scores_9b"]) and not _is_good_ir(r["locked_scores_27b"]))
    neither = sum(1 for r in audit_rows if not _is_good_ir(r["locked_scores_9b"]) and not _is_good_ir(r["locked_scores_27b"]))
    flagged_cnt = sum(1 for r in audit_rows if r["needs_rubric_verification"])
    unc9_docs = sum(1 for r in audit_rows if len(r["locked_scores_9b"]["uncertain_cases"]) > 0)
    unc27_docs = sum(1 for r in audit_rows if len(r["locked_scores_27b"]["uncertain_cases"]) > 0)

    # Tables HTML
    s_sub_rows = [
        ("S1 — Đủ hoạt động bắt buộc", s9["s1_mean"], s27["s1_mean"]),
        ("S2 — Không thêm / diễn giải sai hoạt động", s9["s2_mean"], s27["s2_mean"]),
        ("S3 — Đúng điều kiện rẽ nhánh", s9["s3_mean"], s27["s3_mean"]),
        ("S4 — Đúng vai trò thực hiện", s9["s4_mean"], s27["s4_mean"]),
        ("S5 — Quan hệ trình tự phù hợp văn bản", s9["s5_mean"], s27["s5_mean"]),
    ]
    s_html = "".join(
        f"<tr><td>{html.escape(lbl)}</td>"
        f'<td class="num b9">{_fmt_num(v9)}</td>'
        f'<td class="num b27">{_fmt_num(v27)}</td>'
        f'<td class="num">{_fmt_delta(v9, v27)}</td>'
        f'<td class="bar-cell">{_bar_pair_svg(v9, v27, 5.0, 140)}</td></tr>'
        for lbl, v9, v27 in s_sub_rows
    )

    c_html = "".join(
        f'<tr{" class=row-alert" if ck == "and" else ""}>'
        f"<td>{html.escape(clbl)}</td>"
        f'<td class="num muted">{s9["construct_profile"].get(ck, {}).get("n_present", 0)}/{s27["construct_profile"].get(ck, {}).get("n_present", 0)}</td>'
        f'<td class="num b9">{_fmt_num(s9["construct_profile"].get(ck, {}).get("mean_score"))}</td>'
        f'<td class="num b27">{_fmt_num(s27["construct_profile"].get(ck, {}).get("mean_score"))}</td>'
        f'<td class="num">{_fmt_delta(s9["construct_profile"].get(ck, {}).get("mean_score"), s27["construct_profile"].get(ck, {}).get("mean_score"))}</td>'
        f'<td class="bar-cell">{_bar_pair_svg(s9["construct_profile"].get(ck, {}).get("mean_score"), s27["construct_profile"].get(ck, {}).get("mean_score"), 5.0, 130)}</td></tr>'
        for ck, clbl in CONSTRUCT_META
    )

    sp_html = "".join(
        f"<tr><td><strong>{code}</strong> — {html.escape(label)}</td>"
        f'<td class="num">{_fmt_rho(corr_both[code]["qwen3.5-9b"]["q3"]["rho"], corr_both[code]["qwen3.5-9b"]["q3"]["ci"])}</td>'
        f'<td class="num">{_fmt_rho(corr_both[code]["qwen3.5-9b"]["q5"]["rho"], corr_both[code]["qwen3.5-9b"]["q5"]["ci"])}</td>'
        f'<td class="num">{_fmt_rho(corr_both[code]["qwen3.5-27b"]["q3"]["rho"], corr_both[code]["qwen3.5-27b"]["q3"]["ci"])}</td>'
        f'<td class="num">{_fmt_rho(corr_both[code]["qwen3.5-27b"]["q5"]["rho"], corr_both[code]["qwen3.5-27b"]["q5"]["ci"])}</td></tr>'
        for code, label, _ in FEATURE_META
    )

    bucket_html = (
        _bucket_rows(
            audit_rows,
            "F3 · Số cổng",
            [
                ("Ít cổng (F3 ≤ 1)", lambda f: f["F3_num_gateways_xor_and"] <= 1),
                ("Trung bình (2 ≤ F3 ≤ 3)", lambda f: 2 <= f["F3_num_gateways_xor_and"] <= 3),
                ("Nhiều cổng (F3 ≥ 4)", lambda f: f["F3_num_gateways_xor_and"] >= 4),
            ],
        )
        + _bucket_rows(
            audit_rows,
            "F1 · Độ dài",
            [
                ("Ngắn (F1 ≤ 80 từ)", lambda f: f["F1_text_length_words"] <= 80),
                ("Trung bình (81–160 từ)", lambda f: 81 <= f["F1_text_length_words"] <= 160),
                ("Dài (F1 > 160 từ)", lambda f: f["F1_text_length_words"] > 160),
            ],
        )
        + _bucket_rows(
            audit_rows,
            "F2 · Hoạt động",
            [
                ("Đơn giản (F2 ≤ 6)", lambda f: f["F2_num_activities"] <= 6),
                ("Trung bình (7 ≤ F2 ≤ 12)", lambda f: 7 <= f["F2_num_activities"] <= 12),
                ("Phức tạp (F2 ≥ 13)", lambda f: f["F2_num_activities"] >= 13),
            ],
        )
    )

    ce_html = []
    for code, desc, dim in CE_META:
        i9, d9 = ce_inst_9[code], ce_docs_9[code]
        i27, d27 = ce_inst_27[code], ce_docs_27[code]
        red = f"-{round((1 - i27 / i9) * 100)}%" if i9 > 0 else "—"
        row_cls = ' class="row-alert"' if i9 >= 10 else ""
        ce_html.append(
            f"<tr{row_cls}>"
            f"<td><strong>{code}</strong></td>"
            f"<td>{html.escape(desc)}</td>"
            f'<td class="muted">{html.escape(dim)}</td>'
            f'<td class="num b9"><strong>{i9}</strong> <span class="muted">({d9}/{n_docs})</span></td>'
            f'<td class="num b27"><strong>{i27}</strong> <span class="muted">({d27}/{n_docs})</span></td>'
            f'<td class="num">{red}</td>'
            f'<td class="bar-cell">{_err_bar_svg(i9, i27, max_ce, 115)}</td>'
            f"</tr>"
        )

    # Split full 45-doc appendix cleanly across Pages 4 and 5 (23 + 22)
    chunk_size = 23
    doc_chunks = [audit_sorted[i : i + chunk_size] for i in range(0, len(audit_sorted), chunk_size)]
    total_pages = 3 + len(doc_chunks)

    appendix_pages = []
    for p_idx, chunk in enumerate(doc_chunks, start=4):
        start_num = (p_idx - 4) * chunk_size + 1
        end_num = start_num + len(chunk) - 1
        appendix_pages.append(
            f"""
<div class="page">
  <div class="doc-header">
    <div class="doc-kicker">Phụ lục Chi tiết · Ma trận Kết quả Đầy đủ N = {n_docs} Văn bản PET (Sắp xếp Tăng dần theo Độ phức tạp)</div>
    <div class="doc-title">Chi tiết Đánh giá từng Văn bản ({start_num}–{end_num} / {n_docs})</div>
    <div class="meta-strip">
      <span><strong>Sắp xếp:</strong> F3 (Số cổng) → F2 (Hoạt động) → F1 (Số từ)</span>
      <span><strong>Ký hiệu Q1/Q2:</strong> <span class="ok-mark">Đ</span> = Đạt · <span class="fail-mark">L</span> = Lỗi</span>
    </div>
  </div>
  <table class="compact-table">
    <thead>
      <tr>
        <th>Văn bản</th>
        <th class="num">F1<br>Từ</th>
        <th class="num">F2<br>HĐ</th>
        <th class="num">F3<br>Cổng</th>
        <th class="num">F6<br>Luồng</th>
        <th class="center">9B<br>Q1/Q2</th>
        <th class="center">9B<br>Q3 · Q5</th>
        <th>Lỗi 9B</th>
        <th class="center">27B<br>Q1/Q2</th>
        <th class="center">27B<br>Q3 · Q5</th>
        <th>Lỗi 27B</th>
        <th>Phân vùng</th>
      </tr>
    </thead>
    <tbody>
      {_render_doc_matrix_rows(chunk)}
    </tbody>
  </table>
  <div class="page-footer">
    <span>Text-to-BPMN Evaluation Framework · Pilot Study Full (N = {n_docs} PET v1.1)</span>
    <span>Trang {p_idx} / {total_pages}</span>
  </div>
</div>"""
        )

    sha_short = sha_meta["sha256"][:16] + "..." + sha_meta["sha256"][-8:]
    g9_3 = s9["good_ir_sensitivity"]["threshold_3"]["rate"] * 100
    g9_4 = s9["good_ir_sensitivity"]["threshold_4"]["rate"] * 100
    g9_5 = s9["good_ir_sensitivity"]["threshold_5"]["rate"] * 100
    g27_3 = s27["good_ir_sensitivity"]["threshold_3"]["rate"] * 100
    g27_4 = s27["good_ir_sensitivity"]["threshold_4"]["rate"] * 100
    g27_5 = s27["good_ir_sensitivity"]["threshold_5"]["rate"] * 100

    return f"""<!DOCTYPE html>
<html lang="vi">
<head>
<meta charset="UTF-8">
<title>Bảng Số liệu Thực nghiệm Full PET (N={n_docs})</title>
<style>
  @page {{
    size: A4 portrait;
    margin: 11mm 13mm 11mm 13mm;
  }}
  * {{ box-sizing: border-box; }}
  body {{
    font-family: -apple-system, BlinkMacSystemFont, "Helvetica Neue", Arial, sans-serif;
    color: #0F172A;
    font-size: 8.9pt;
    line-height: 1.35;
    margin: 0;
    padding: 0;
    -webkit-print-color-adjust: exact;
    print-color-adjust: exact;
  }}
  .page {{ page-break-after: always; }}
  .page:last-child {{ page-break-after: auto; }}

  .doc-header {{
    border-bottom: 2px solid #1E3A5F;
    padding-bottom: 7px;
    margin-bottom: 10px;
  }}
  .doc-kicker {{
    font-size: 7.4pt;
    text-transform: uppercase;
    letter-spacing: 0.07em;
    color: #2563EB;
    font-weight: 700;
    margin-bottom: 2px;
  }}
  .doc-title {{
    font-size: 13.8pt;
    font-weight: 700;
    color: #0F172A;
    margin: 0 0 4px 0;
  }}
  .meta-strip {{
    display: flex;
    flex-wrap: wrap;
    gap: 10px;
    font-size: 7.6pt;
    color: #475569;
  }}
  .meta-strip code {{
    background: #F1F5F9;
    padding: 1px 4px;
    border-radius: 3px;
    font-size: 7.2pt;
    color: #1E293B;
  }}

  h2 {{
    font-size: 10.8pt;
    font-weight: 700;
    color: #1E3A5F;
    border-left: 3.5px solid #2563EB;
    padding-left: 8px;
    margin: 8px 0 6px 0;
  }}
  h3 {{
    font-size: 9pt;
    font-weight: 700;
    color: #1E293B;
    margin: 8px 0 4px 0;
  }}
  .lead {{
    font-size: 8.3pt;
    color: #334155;
    margin: 0 0 7px 0;
  }}

  .kpi-grid {{
    display: grid;
    grid-template-columns: repeat(4, 1fr);
    gap: 7px;
    margin-bottom: 9px;
  }}
  .kpi {{
    background: #F8FAFC;
    border: 1px solid #E2E8F0;
    border-top: 2.5px solid #1E3A5F;
    border-radius: 5px;
    padding: 6px 8px;
  }}
  .kpi-label {{
    font-size: 7.1pt;
    color: #64748B;
    text-transform: uppercase;
    letter-spacing: 0.04em;
    font-weight: 600;
  }}
  .kpi-vals {{
    margin-top: 3px;
    font-size: 10pt;
    font-weight: 700;
  }}
  .kpi-sub {{
    font-size: 7.1pt;
    color: #64748B;
    margin-top: 2px;
  }}
  .b9 {{ color: #1D4ED8; }}
  .b27 {{ color: #0F766E; }}

  .legend {{
    display: inline-flex;
    gap: 14px;
    font-size: 7.6pt;
    color: #475569;
    margin-bottom: 4px;
  }}
  .swatch {{
    display: inline-block;
    width: 9px;
    height: 9px;
    border-radius: 2px;
    margin-right: 4px;
    vertical-align: -1px;
  }}

  table {{
    width: 100%;
    border-collapse: collapse;
    font-size: 8.1pt;
    margin-bottom: 8px;
  }}
  thead th {{
    background: #1E3A5F;
    color: #FFFFFF;
    font-weight: 600;
    text-align: left;
    padding: 4.5px 5.5px;
    border-bottom: 2px solid #0F172A;
    font-size: 7.6pt;
  }}
  thead th.num, thead th.center {{ text-align: center; }}
  tbody td {{
    padding: 3.9px 5.5px;
    border-bottom: 1px solid #E2E8F0;
    vertical-align: middle;
  }}
  tbody tr:nth-child(even) {{ background: #FAFCFF; }}
  tbody tr.row-alert {{ background: #FEF2F2; }}
  tbody tr.z-ok {{ background: #F0FDF4; }}
  tbody tr.z-mid {{ background: #FFFBEB; }}
  tbody tr.z-hard {{ background: #FEF2F2; }}
  td.grp-cell {{ background: #F8FAFC !important; border-right: 1px solid #CBD5E1; color: #1E3A5F; font-size: 7.8pt; }}
  td.num {{ text-align: center; font-variant-numeric: tabular-nums; }}
  td.center {{ text-align: center; }}
  td.bar-cell {{ text-align: center; padding-top: 2px; padding-bottom: 2px; }}
  .muted {{ color: #64748B; font-size: 7.4pt; }}
  .ci {{ color: #64748B; font-size: 6.9pt; font-weight: 400; }}

  table.compact-table {{ font-size: 7.5pt; }}
  table.compact-table thead th {{ padding: 4px 4px; font-size: 7.1pt; }}
  table.compact-table tbody td {{ padding: 3.1px 4px; }}
  td.ce-cell {{ font-size: 7pt; color: #334155; max-width: 82px; }}

  .pill {{
    display: inline-block;
    min-width: 17px;
    padding: 0.5px 4.5px;
    border-radius: 9px;
    font-size: 7.3pt;
    font-weight: 700;
    text-align: center;
  }}
  .pill-hi {{ background: #DCFCE7; color: #166534; }}
  .pill-mid {{ background: #FEF3C7; color: #92400E; }}
  .pill-lo {{ background: #FEE2E2; color: #991B1B; }}
  .pill-na {{ background: #F1F5F9; color: #64748B; }}

  .ok-mark {{ color: #15803D; font-weight: 700; font-size: 7.4pt; }}
  .fail-mark {{ color: #B91C1C; font-weight: 700; font-size: 7.4pt; }}

  .corr-strong {{ color: #B91C1C; font-weight: 700; }}
  .corr-med {{ color: #B45309; font-weight: 600; }}
  .corr-weak {{ color: #475569; }}

  .zone {{
    display: inline-block;
    padding: 1px 5px;
    border-radius: 4px;
    font-size: 6.9pt;
    font-weight: 600;
    white-space: nowrap;
  }}
  .zone-ok {{ background: #DCFCE7; color: #166534; }}
  .zone-mid {{ background: #FEF3C7; color: #92400E; }}
  .zone-hard {{ background: #FEE2E2; color: #991B1B; }}

  .callout {{
    background: #F8FAFC;
    border: 1px solid #CBD5E1;
    border-left: 3.5px solid #1E3A5F;
    border-radius: 4px;
    padding: 6.5px 9px;
    font-size: 7.9pt;
    color: #334155;
    margin-top: 5px;
  }}
  .callout strong {{ color: #0F172A; }}

  .grid-2x2 {{
    display: grid;
    grid-template-columns: repeat(4, 1fr);
    gap: 7px;
    margin: 6px 0 8px 0;
  }}
  .box-stat {{
    border: 1px solid #E2E8F0;
    border-radius: 5px;
    padding: 7px 8px;
    text-align: center;
    background: #FFFFFF;
  }}
  .box-stat .big {{ font-size: 13pt; font-weight: 700; }}
  .box-stat .lbl {{ font-size: 7.3pt; color: #475569; margin-top: 2px; }}

  .page-footer {{
    margin-top: 7px;
    padding-top: 4px;
    border-top: 1px solid #E2E8F0;
    display: flex;
    justify-content: space-between;
    font-size: 7pt;
    color: #64748B;
  }}
</style>
</head>
<body>

<!-- ==================== PAGE 1: HỒ SƠ NĂNG LỰC (RQ1.1) ==================== -->
<div class="page">
  <div class="doc-header">
    <div class="doc-kicker">Báo cáo Bảng Số liệu Thực nghiệm Pilot Study Đầy đủ · Text-to-BPMN Evaluation Framework</div>
    <div class="doc-title">Xây dựng Khung Đánh giá Mô hình Ngôn ngữ Nhỏ trong Text-to-BPMN</div>
    <div class="meta-strip">
      <span><strong>Dữ liệu:</strong> PET v1.1 (N = {n_docs} văn bản có chú giải)</span>
      <span><strong>Mô hình:</strong> <code>qwen/qwen3.5-9b</code> vs <code>qwen/qwen3.5-27b</code> (không tinh chỉnh)</span>
      <span><strong>Chấm ẩn danh:</strong> <code>google/gemini-3.8-flash</code> (medium)</span>
      <span><strong>SHA-256 cố định điểm:</strong> <code>{sha_short}</code></span>
      <span><strong>Chi phí toàn bộ:</strong> ${total_cost:.2f}</span>
    </div>
  </div>

  <h2>1. Hồ sơ Năng lực Mô hình Nhỏ vs Đối chứng Cùng họ (RQ1.1 · N = {n_docs})</h2>
  <p class="lead">Đánh giá trực tiếp trên <strong>cấu trúc JSON trung gian (IR)</strong> qua 5 chiều (Q1–Q5); hai kết quả chính là <strong>độ đúng ngữ nghĩa (Q3)</strong> và <strong>độ đúng hành vi theo văn bản (Q5)</strong>. Toàn bộ 90 bản JSON IR (45 × 2) được ẩn danh, chấm độc lập và cố định điểm bằng SHA-256 trước khi đối chiếu.</p>

  <div class="kpi-grid">
    <div class="kpi">
      <div class="kpi-label">Kỹ thuật (Q1) · Cú pháp (Q2)</div>
      <div class="kpi-vals"><span class="b9">{s9['q1_pass_rate']*100:.1f}% / {s9['q2_pass_rate']*100:.1f}%</span> <span class="muted">vs</span> <span class="b27">{s27['q1_pass_rate']*100:.0f}% / {s27['q2_pass_rate']*100:.1f}%</span></div>
      <div class="kpi-sub">27B đạt 45/45 Q1 · 9B đạt 34/45 Q1</div>
    </div>
    <div class="kpi">
      <div class="kpi-label">Ngữ nghĩa — Q3 (Thang 1–5)</div>
      <div class="kpi-vals"><span class="b9">{_fmt_num(s9['q3_mean'])}</span> <span class="muted">vs</span> <span class="b27">{_fmt_num(s27['q3_mean'])}</span></div>
      <div class="kpi-sub">Chênh lệch Δ = {_fmt_delta(s9['q3_mean'], s27['q3_mean'])} điểm</div>
    </div>
    <div class="kpi">
      <div class="kpi-label">Hành vi — Q5 (Thang 1–5)</div>
      <div class="kpi-vals"><span class="b9">{_fmt_num(s9['q5_mean'])}</span> <span class="muted">vs</span> <span class="b27">{_fmt_num(s27['q5_mean'])}</span></div>
      <div class="kpi-sub">Chênh lệch Δ = {_fmt_delta(s9['q5_mean'], s27['q5_mean'])} điểm</div>
    </div>
    <div class="kpi">
      <div class="kpi-label">Tỷ lệ Good IR (Q3 ≥ 4, không CE)</div>
      <div class="kpi-vals"><span class="b9">{g9_4:.1f}%</span> <span class="muted">vs</span> <span class="b27">{g27_4:.1f}%</span></div>
      <div class="kpi-sub">Chi phí 9B thấp hơn 10.6× (${c9:.3f} vs ${c27:.3f})</div>
    </div>
  </div>

  <h3>Bảng 1A. Tổng hợp 5 chiều chất lượng, độ nhạy ngưỡng Good IR và trạng thái Uncertain</h3>
  <table>
    <thead>
      <tr>
        <th>Mô hình</th>
        <th class="num">Q1 Kỹ thuật</th>
        <th class="num">Q2 Cú pháp</th>
        <th class="num">Q3 Ngữ nghĩa</th>
        <th class="num">Q4 Dễ đọc</th>
        <th class="num">Q5 Hành vi</th>
        <th class="num">Good IR (≥3 / ≥4 / ≥5)</th>
        <th class="num">Uncertain</th>
      </tr>
    </thead>
    <tbody>
      <tr>
        <td><strong class="b9">Qwen3.5-9B</strong> <span class="muted">(chính)</span></td>
        <td class="num">{s9['q1_pass_rate']*100:.1f}% ({int(round(s9['q1_pass_rate']*n_docs))}/{n_docs})</td>
        <td class="num">{s9['q2_pass_rate']*100:.1f}% ({int(round(s9['q2_pass_rate']*n_docs))}/{n_docs})</td>
        <td class="num b9"><strong>{_fmt_num(s9['q3_mean'])}</strong></td>
        <td class="num">{_fmt_num(s9['q4_clarity_mean'])}</td>
        <td class="num b9"><strong>{_fmt_num(s9['q5_mean'])}</strong></td>
        <td class="num">{g9_3:.1f}% / <strong>{g9_4:.1f}%</strong> / {g9_5:.1f}%</td>
        <td class="num">{s9['uncertain_rate']*100:.1f}% ({unc9_docs}/{n_docs})</td>
      </tr>
      <tr>
        <td><strong class="b27">Qwen3.5-27B</strong> <span class="muted">(đối chứng)</span></td>
        <td class="num">{s27['q1_pass_rate']*100:.1f}% ({int(round(s27['q1_pass_rate']*n_docs))}/{n_docs})</td>
        <td class="num">{s27['q2_pass_rate']*100:.1f}% ({int(round(s27['q2_pass_rate']*n_docs))}/{n_docs})</td>
        <td class="num b27"><strong>{_fmt_num(s27['q3_mean'])}</strong></td>
        <td class="num">{_fmt_num(s27['q4_clarity_mean'])}</td>
        <td class="num b27"><strong>{_fmt_num(s27['q5_mean'])}</strong></td>
        <td class="num">{g27_3:.1f}% / <strong>{g27_4:.1f}%</strong> / {g27_5:.1f}%</td>
        <td class="num">{s27['uncertain_rate']*100:.1f}% ({unc27_docs}/{n_docs})</td>
      </tr>
    </tbody>
  </table>

  <h3>Bảng 1B. Phân rã 5 thành phần Ngữ nghĩa (S1–S5) và Năng lực theo 5 Cấu trúc BPMN</h3>
  <div class="legend">
    <span><span class="swatch" style="background:#2563EB;"></span>Qwen3.5-9B</span>
    <span><span class="swatch" style="background:#0F766E;"></span>Qwen3.5-27B</span>
  </div>
  <table>
    <thead>
      <tr>
        <th>Thành phần Ngữ nghĩa (Q3: S1–S5)</th>
        <th class="num">9B (Mean)</th>
        <th class="num">27B (Mean)</th>
        <th class="num">Δ (9B−27B)</th>
        <th class="center">So sánh (Thang 0–5)</th>
      </tr>
    </thead>
    <tbody>{s_html}</tbody>
  </table>

  <table>
    <thead>
      <tr>
        <th>Cấu trúc BPMN trong văn bản</th>
        <th class="num">Số mẫu (9B/27B)</th>
        <th class="num">9B (Mean)</th>
        <th class="num">27B (Mean)</th>
        <th class="num">Δ (9B−27B)</th>
        <th class="center">So sánh (Thang 0–5)</th>
      </tr>
    </thead>
    <tbody>{c_html}</tbody>
  </table>

  <div class="callout">
    <strong>Nhận định chính (Mục 1):</strong> Trên cả 45 văn bản PET, <strong>Qwen3.5-9B</strong> xử lý khá tốt phần trích xuất thực thể (hoạt động S1 = 4.18, không bịa S2 = 4.04, vai trò S4 = 4.00, đa vai trò = 3.89), nhưng suy giảm rõ ở luồng điều khiển: rẽ nhánh XOR (2.79 vs 3.76), vòng lặp (2.57 vs 4.08) và yếu nhất là <strong>song song AND (1.89 vs 3.80; Δ = −1.91)</strong>.
  </div>

  <div class="page-footer">
    <span>Text-to-BPMN Evaluation Framework · Pilot Study Full (N = {n_docs} PET v1.1)</span>
    <span>Trang 1 / {total_pages}</span>
  </div>
</div>

<!-- ==================== PAGE 2: NGƯỠNG 9B & 27B (RQ1.2) ==================== -->
<div class="page">
  <div class="doc-header">
    <div class="doc-kicker">Mục 2 · Phân tích Ngưỡng Độ phức tạp — Chất lượng (RQ1.2 · N = {n_docs})</div>
    <div class="doc-title">Ngưỡng Đáp ứng theo Độ phức tạp của Qwen3.5-9B và Qwen3.5-27B</div>
    <div class="meta-strip">
      <span><strong>Phép đo:</strong> Tương quan hạng Spearman (ρ) &amp; 95% Bootstrap CI (500 lần)</span>
      <span><strong>Phân tầng:</strong> So sánh trực tiếp hiệu năng 9B vs 27B theo F3 (Cổng), F1 (Độ dài), F2 (Hoạt động)</span>
    </div>
  </div>

  <h2>2A. Tương quan giữa 6 Đặc trưng Độ phức tạp (F1–F6) với Q3 và Q5</h2>
  <p class="lead">Tô đỏ khi <strong>ρ ≤ −0.60</strong> (suy giảm chất lượng mạnh). Số cổng điều khiển (<strong>F3</strong>) và số quan hệ luồng (<strong>F6</strong>) là hai yếu tố kéo tụt điểm của 9B mạnh nhất, trong khi số vai trò (<strong>F4</strong>) ảnh hưởng rất nhỏ.</p>

  <table>
    <thead>
      <tr>
        <th>Đặc trưng độ phức tạp đầu vào (N = {n_docs})</th>
        <th class="num">9B · Q3 (ρ &amp; 95% CI)</th>
        <th class="num">9B · Q5 (ρ &amp; 95% CI)</th>
        <th class="num">27B · Q3 (ρ &amp; 95% CI)</th>
        <th class="num">27B · Q5 (ρ &amp; 95% CI)</th>
      </tr>
    </thead>
    <tbody>{sp_html}</tbody>
  </table>

  <h2>2B. Bảng Phân tầng Ngưỡng Vận hành (9B vs 27B theo F3, F1, F2)</h2>
  <p class="lead">Chia 45 văn bản PET thành 3 tầng độ phức tạp trên từng trục đặc trưng chính để xác định rõ <strong>vùng 9B đáp ứng tốt</strong>, <strong>vùng cần nâng lên 27B</strong> và <strong>vùng cả hai đều cần kiểm tra thủ công</strong>.</p>

  <table>
    <thead>
      <tr>
        <th>Trục đặc trưng</th>
        <th>Phân tầng độ phức tạp</th>
        <th class="num">N</th>
        <th class="num">9B · Q3</th>
        <th class="num">9B · Q5</th>
        <th class="num">9B · Good IR</th>
        <th class="num">27B · Q3</th>
        <th class="num">27B · Q5</th>
        <th class="num">27B · Good IR</th>
      </tr>
    </thead>
    <tbody>{bucket_html}</tbody>
  </table>

  <div class="callout">
    <strong>Ba Ngưỡng Vận hành cho Triển khai Nội bộ (Quan sát thực nghiệm trên N = {n_docs} PET):</strong><br>
    • <strong>Vùng 1 — 9B đáp ứng tương đương 27B (<code>F3 ≤ 1 cổng</code> hoặc <code>F1 ≤ 80 từ</code> hoặc <code>F2 ≤ 6 hoạt động</code>):</strong> 9B đạt <strong>73%–77% Good IR</strong> (Q3 = 4.08–4.18, Q5 = 4.23–4.38), tương đương hoặc nhỉnh hơn 27B (62%–82%) với chi phí thấp hơn ~10×.<br>
    • <strong>Vùng 2 — Phân hóa mạnh, 27B vượt trội (<code>2–3 cổng</code> hoặc <code>81–160 từ</code>):</strong> 9B tụt mạnh về <strong>20%–23% Good IR</strong> (Q5 ≈ 2.5–2.7), trong khi 27B giữ mức <strong>40%–59% Good IR</strong> (Q5 ≈ 3.7–4.1).<br>
    • <strong>Vùng 3 — Cần kiểm tra kỹ ngay cả với 27B (<code>F3 ≥ 4 cổng</code> hoặc <code>F1 &gt; 160 từ</code> hoặc <code>F2 ≥ 13 hoạt động</code>):</strong> 9B gần như thất bại hoàn toàn (<strong>0%–12% Good IR</strong>), và 27B cũng giảm xuống <strong>10%–36% Good IR</strong> — cần rà soát con người hoặc tách nhỏ quy trình.
  </div>

  <div class="page-footer">
    <span>Text-to-BPMN Evaluation Framework · Pilot Study Full (N = {n_docs} PET v1.1)</span>
    <span>Trang 2 / {total_pages}</span>
  </div>
</div>

<!-- ==================== PAGE 3: PHÂN BỐ LỖI (RQ1.3) ==================== -->
<div class="page">
  <div class="doc-header">
    <div class="doc-kicker">Mục 3 · Phân loại Lỗi Nghiêm trọng (CE1–CE8) &amp; Kiểm soát Thiên lệch (RQ1.3 · N = {n_docs})</div>
    <div class="doc-title">Phân bố 8 Nhóm Lỗi Nghiêm trọng và Đối chiếu 9B – 27B</div>
    <div class="meta-strip">
      <span><strong>Tổng số lượt lỗi:</strong> 9B = {sum(ce_inst_9.values())} lượt vs 27B = {sum(ce_inst_27.values())} lượt (giảm {round((1 - sum(ce_inst_27.values())/max(1, sum(ce_inst_9.values())))*100)}%)</span>
      <span><strong>Khoanh vùng khác biệt:</strong> {flagged_cnt}/{n_docs} văn bản được gắn cờ xác minh</span>
    </div>
  </div>

  <h2>3A. Phân bố 8 Loại Lỗi Nghiêm trọng (CE1–CE8)</h2>
  <p class="lead">Báo cáo song song <strong>số lượt lỗi</strong> và <strong>số văn bản mắc lỗi (/{n_docs})</strong>. Toàn bộ mã lỗi đều có vị trí phần tử IR và trích dẫn văn bản nguồn.</p>

  <div class="legend">
    <span><span class="swatch" style="background:#DC2626;"></span>Qwen3.5-9B ({sum(ce_inst_9.values())} lượt lỗi)</span>
    <span><span class="swatch" style="background:#64748B;"></span>Qwen3.5-27B ({sum(ce_inst_27.values())} lượt lỗi)</span>
  </div>

  <table>
    <thead>
      <tr>
        <th style="width:7%;">Mã</th>
        <th style="width:28%;">Loại lỗi nghiêm trọng</th>
        <th style="width:17%;">Chiều liên quan</th>
        <th class="num" style="width:13%;">9B · Lượt (VB)</th>
        <th class="num" style="width:13%;">27B · Lượt (VB)</th>
        <th class="num" style="width:8%;">Giảm</th>
        <th class="center" style="width:14%;">So sánh</th>
      </tr>
    </thead>
    <tbody>{"".join(ce_html)}</tbody>
  </table>

  <h2>3B. Ma trận Đối chiếu 2×2 (Good IR ≥ 4, không CE) &amp; Trạng thái Uncertain</h2>
  <p class="lead">Phân loại {n_docs} văn bản sau khi <strong>mở tên 9B vs 27B</strong> (không chỉnh sửa điểm đã cố định). Hai trường hợp <em>chỉ 9B đạt chuẩn</em> minh chứng rõ nguyên tắc không coi 27B là đáp án chuẩn tuyệt đối.</p>

  <div class="grid-2x2">
    <div class="box-stat" style="border-top:3px solid #16A34A;">
      <div class="big" style="color:#15803D;">{both_good} / {n_docs}</div>
      <div class="lbl"><strong>Cả 9B &amp; 27B cùng đạt Good IR</strong><br>({both_good/n_docs*100:.1f}%)</div>
    </div>
    <div class="box-stat" style="border-top:3px solid #D97706;">
      <div class="big" style="color:#B45309;">{only_27} / {n_docs}</div>
      <div class="lbl"><strong>Chỉ 27B đạt Good IR</strong><br>({only_27/n_docs*100:.1f}% · Vùng lợi ích 27B)</div>
    </div>
    <div class="box-stat" style="border-top:3px solid #2563EB;">
      <div class="big" style="color:#1D4ED8;">{only_9} / {n_docs}</div>
      <div class="lbl"><strong>Chỉ 9B đạt Good IR</strong><br>({only_9/n_docs*100:.1f}% · 27B không tuyệt đối)</div>
    </div>
    <div class="box-stat" style="border-top:3px solid #DC2626;">
      <div class="big" style="color:#B91C1C;">{neither} / {n_docs}</div>
      <div class="lbl"><strong>Cả hai chưa đạt Good IR</strong><br>({neither/n_docs*100:.1f}% · Cần rà soát kỹ)</div>
    </div>
  </div>

  <table>
    <thead>
      <tr>
        <th>Chỉ số Kiểm soát Chất lượng &amp; Chi phí Thực nghiệm (N = {n_docs})</th>
        <th class="num">Qwen3.5-9B</th>
        <th class="num">Qwen3.5-27B</th>
        <th class="num">Ghi chú</th>
      </tr>
    </thead>
    <tbody>
      <tr>
        <td>Tỷ lệ văn bản có ít nhất 1 mục <strong>Chưa đủ căn cứ kết luận (Uncertain)</strong></td>
        <td class="num">{unc9_docs}/{n_docs} ({unc9_docs/n_docs*100:.1f}%)</td>
        <td class="num">{unc27_docs}/{n_docs} ({unc27_docs/n_docs*100:.1f}%)</td>
        <td class="muted">Báo cáo riêng, không gộp vào đạt/lỗi</td>
      </tr>
      <tr>
        <td>Số văn bản được gắn cờ khoanh vùng khác biệt 9B–27B sau cố định điểm</td>
        <td class="num" colspan="2"><strong>{flagged_cnt} / {n_docs} ({flagged_cnt/n_docs*100:.1f}%)</strong></td>
        <td class="muted">Xuất kèm phiếu kiểm tra chéo thủ công</td>
      </tr>
      <tr>
        <td>Tổng chi phí sinh JSON IR qua OpenRouter (45 văn bản)</td>
        <td class="num b9"><strong>${c9:.4f}</strong></td>
        <td class="num b27"><strong>${c27:.4f}</strong></td>
        <td class="muted">Judge (90 lượt): ${cj:.4f} · Tổng: ${total_cost:.3f}</td>
      </tr>
    </tbody>
  </table>

  <div class="callout">
    <strong>Tổng kết Đặc trưng Lỗi (Mục 3):</strong><br>
    • <strong>Bốn lỗi chi phối ở 9B:</strong> <code>CE3</code> (sai XOR: 19 lượt), <code>CE4</code> (sai song song AND: 13 lượt), <code>CE1</code> (thiếu bước: 10 lượt) và <code>CE6</code> (sai vòng lặp: 9 lượt) — chiếm <strong>73% tổng số lượt lỗi</strong> của 9B (51/70).<br>
    • <strong>Điểm vượt trội rõ nhất khi lên 27B:</strong> Lỗi vòng lặp <code>CE6</code> giảm từ 9 → 1 (−89%), lỗi kết thúc <code>CE7</code> giảm từ 8 → 1 (−88%), lỗi song song <code>CE4</code> giảm từ 13 → 5 (−62%). Ngược lại, <code>CE3</code> (XOR: 12 lượt) và <code>CE2</code> (thứ tự: 6 lượt) vẫn là lỗi dai dẳng ngay cả ở 27B trên quy trình phức tạp.<br>
    • <strong>Lưu ý khoa học:</strong> Số liệu phản ánh kết quả thực nghiệm đầy đủ trên <strong>tập Pilot PET (N = 45)</strong>; cần đối chứng tiếp trên tập chính độc lập (Main Study) và hoàn tất phiếu kiểm tra chéo thủ công để hiệu chuẩn mô hình chấm điểm.
  </div>

  <div class="page-footer">
    <span>Text-to-BPMN Evaluation Framework · Pilot Study Full (N = {n_docs} PET v1.1)</span>
    <span>Trang 3 / {total_pages}</span>
  </div>
</div>

{"".join(appendix_pages)}

</body>
</html>
"""


def export_pdf(dataset_key: str, output_pdf: Path) -> Path:
    html_str = build_report_html(dataset_key)
    html_path = output_pdf.with_suffix(".html")
    html_path.parent.mkdir(parents=True, exist_ok=True)
    html_path.write_text(html_str, encoding="utf-8")

    cmd = [
        CHROME_BIN,
        "--headless=new",
        "--disable-gpu",
        "--no-pdf-header-footer",
        f"--print-to-pdf={output_pdf}",
        html_path.as_uri(),
    ]
    res = subprocess.run(cmd, capture_output=True, text=True, check=False)
    if res.returncode != 0 or not output_pdf.exists():
        raise RuntimeError(f"Chrome PDF export failed (code {res.returncode}): {res.stderr}")
    print(f"Exported HTML -> {html_path}")
    print(f"Exported PDF  -> {output_pdf} ({output_pdf.stat().st_size} bytes)")
    return output_pdf


def main() -> None:
    parser = argparse.ArgumentParser(description="Export clean scientific PDF report from locked evaluation results.")
    parser.add_argument("--dataset", default="pilot_pet", choices=["pilot_pet", "main_study"])
    parser.add_argument(
        "--output",
        type=Path,
        default=PROJECT_ROOT / "results" / "pilot_pet" / "reports" / "bang_so_lieu_thuc_nghiem_pilot45.pdf",
    )
    args = parser.parse_args()
    export_pdf(args.dataset, args.output)


if __name__ == "__main__":
    main()
