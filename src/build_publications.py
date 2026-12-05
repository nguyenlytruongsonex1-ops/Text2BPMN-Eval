from __future__ import annotations

import argparse
import html
import json
import subprocess
from collections import Counter
from pathlib import Path
from typing import Any, Dict, List

from src.analyze_results import bootstrap_spearman_ci, spearman_corr
from src.config_loader import PROJECT_ROOT, load_experiment_config
from src.run_blind_judge import verify_lock_integrity
from src.run_generation import load_jsonl

CHROME_BIN = "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome"


def _is_good(s: Dict[str, Any], th: int = 4) -> bool:
    return bool(s.get("q1") and s.get("q2") and (s.get("q3") or 0) >= th and not s.get("critical_errors"))


def _load_metrics(dataset_key: str = "pilot_pet") -> Dict[str, Any]:
    config = load_experiment_config()
    locked = verify_lock_integrity(dataset_key)
    root = PROJECT_ROOT / "results" / dataset_key
    sha_meta = json.loads((root / "blind_eval" / "locked_blind_scores.sha256").read_text(encoding="utf-8"))
    summary = json.loads((root / "reports" / "rq1_summary.json").read_text(encoding="utf-8"))
    audit = json.loads((root / "diff_audit" / "unblinded_diff_audit.json").read_text(encoding="utf-8"))
    sealed_map = json.loads((root / "blind_eval" / "sealed_blind_mapping.json").read_text(encoding="utf-8"))
    docs_by_pid = {
        d["process_id"]: d
        for d in load_jsonl(PROJECT_ROOT / config["datasets"][dataset_key]["processed_file"])
    }

    # Latency & cost
    perf: Dict[str, Dict[str, float]] = {}
    for alias in ["qwen3.5-9b", "qwen3.5-27b"]:
        lats, costs = [], []
        for p in sorted((root / "generations" / alias).glob("*.json")):
            d = json.loads(p.read_text(encoding="utf-8"))
            if d.get("latency_ms"):
                lats.append(float(d["latency_ms"]) / 1000.0)
            costs.append(float((d.get("usage") or {}).get("cost") or 0))
        lats.sort()
        perf[alias] = {
            "mean_lat": round(sum(lats) / max(1, len(lats)), 2),
            "median_lat": round(lats[len(lats) // 2], 2) if lats else 0.0,
            "cost": round(sum(costs), 4),
        }
    judge_cost = round(
        sum(
            float((json.loads(p.read_text(encoding="utf-8")).get("usage") or {}).get("cost") or 0)
            for p in (root / "blind_eval" / "blind_scores").glob("*.json")
        ),
        4,
    )

    # Spearman for both 9B and 27B
    feat_defs = [
        ("F1", "Độ dài văn bản (số từ)", "F1_text_length_words"),
        ("F2", "Số hoạt động (PET)", "F2_num_activities"),
        ("F3", "Số cổng XOR / AND", "F3_num_gateways_xor_and"),
        ("F4", "Số vai trò riêng biệt", "F4_num_unique_roles"),
        ("F5", "Tín hiệu vòng lặp (0/1)", "F5_has_loop_cue"),
        ("F6", "Số quan hệ luồng (PET)", "F6_num_flow_relations"),
    ]
    rows_by_m: Dict[str, List[Dict[str, Any]]] = {"qwen3.5-9b": [], "qwen3.5-27b": []}
    for rec in locked:
        info = sealed_map[rec["blind_sample_id"]]
        alias = info["model_alias"]
        pid = info["process_id"]
        jo = rec.get("judge_output") or {}
        rows_by_m[alias].append(
            {
                "q3": (jo.get("q3_semantic") or {}).get("overall"),
                "q5": (jo.get("q5_behavioral_fidelity") or {}).get("overall"),
                "feats": docs_by_pid.get(pid, {}).get("complexity_features") or {},
            }
        )
    corr: Dict[str, Any] = {}
    for code, label, fkey in feat_defs:
        corr[code] = {"label": label}
        for alias in ["qwen3.5-9b", "qwen3.5-27b"]:
            corr[code][alias] = {}
            for tgt in ["q3", "q5"]:
                pairs = []
                for r in rows_by_m[alias]:
                    fv = r["feats"].get(fkey)
                    if fv is None or not isinstance(r[tgt], (int, float)):
                        continue
                    x = 1.0 if fv is True else (0.0 if fv is False else float(fv))
                    pairs.append((x, float(r[tgt])))
                rho, _ = spearman_corr([p[0] for p in pairs], [p[1] for p in pairs])
                ci = bootstrap_spearman_ci([p[0] for p in pairs], [p[1] for p in pairs])
                corr[code][alias][tgt] = {"rho": rho, "ci": ci}

    # Threshold buckets
    def calc_buckets(specs):
        out = []
        for label, pred in specs:
            sub = [r for r in audit if pred(r["complexity_features"])]
            n = len(sub)
            g9 = sum(1 for r in sub if _is_good(r["locked_scores_9b"]))
            g27 = sum(1 for r in sub if _is_good(r["locked_scores_27b"]))
            out.append(
                {
                    "label": label,
                    "n": n,
                    "q3_9": round(sum(r["locked_scores_9b"]["q3"] for r in sub) / n, 2),
                    "q5_9": round(sum(r["locked_scores_9b"]["q5"] for r in sub) / n, 2),
                    "g9": g9,
                    "g9_pct": round(g9 / n * 100),
                    "q3_27": round(sum(r["locked_scores_27b"]["q3"] for r in sub) / n, 2),
                    "q5_27": round(sum(r["locked_scores_27b"]["q5"] for r in sub) / n, 2),
                    "g27": g27,
                    "g27_pct": round(g27 / n * 100),
                }
            )
        return out

    f3_buckets = calc_buckets(
        [
            ("Ít cổng (F3 ≤ 1)", lambda f: f["F3_num_gateways_xor_and"] <= 1),
            ("Trung bình (2–3 cổng)", lambda f: 2 <= f["F3_num_gateways_xor_and"] <= 3),
            ("Nhiều cổng (F3 ≥ 4)", lambda f: f["F3_num_gateways_xor_and"] >= 4),
        ]
    )
    f1_buckets = calc_buckets(
        [
            ("Ngắn (F1 ≤ 80 từ)", lambda f: f["F1_text_length_words"] <= 80),
            ("Trung bình (81–160 từ)", lambda f: 81 <= f["F1_text_length_words"] <= 160),
            ("Dài (F1 > 160 từ)", lambda f: f["F1_text_length_words"] > 160),
        ]
    )
    f2_buckets = calc_buckets(
        [
            ("Đơn giản (F2 ≤ 6 HĐ)", lambda f: f["F2_num_activities"] <= 6),
            ("Trung bình (7–12 HĐ)", lambda f: 7 <= f["F2_num_activities"] <= 12),
            ("Phức tạp (F2 ≥ 13 HĐ)", lambda f: f["F2_num_activities"] >= 13),
        ]
    )

    # Error counts (instances and unique docs)
    ce9_inst, ce9_doc = Counter(), Counter()
    ce27_inst, ce27_doc = Counter(), Counter()
    for r in audit:
        e9 = [e["code"] for e in r["locked_scores_9b"]["critical_errors"] if e.get("code")]
        e27 = [e["code"] for e in r["locked_scores_27b"]["critical_errors"] if e.get("code")]
        for c in e9:
            ce9_inst[c] += 1
        for c in set(e9):
            ce9_doc[c] += 1
        for c in e27:
            ce27_inst[c] += 1
        for c in set(e27):
            ce27_doc[c] += 1

    both_good = sum(1 for r in audit if _is_good(r["locked_scores_9b"]) and _is_good(r["locked_scores_27b"]))
    only_27 = sum(1 for r in audit if not _is_good(r["locked_scores_9b"]) and _is_good(r["locked_scores_27b"]))
    only_9 = sum(1 for r in audit if _is_good(r["locked_scores_9b"]) and not _is_good(r["locked_scores_27b"]))
    neither = sum(1 for r in audit if not _is_good(r["locked_scores_9b"]) and not _is_good(r["locked_scores_27b"]))

    return {
        "n": len(audit),
        "sha": sha_meta["sha256"],
        "s9": summary["rq1_1_capability"]["qwen3.5-9b"],
        "s27": summary["rq1_1_capability"]["qwen3.5-27b"],
        "mc": summary["rq1_2_feature_multicollinearity"],
        "corr": corr,
        "f3_buckets": f3_buckets,
        "f1_buckets": f1_buckets,
        "f2_buckets": f2_buckets,
        "ce9_inst": ce9_inst,
        "ce9_doc": ce9_doc,
        "ce27_inst": ce27_inst,
        "ce27_doc": ce27_doc,
        "matrix_2x2": {"both": both_good, "only_27": only_27, "only_9": only_9, "neither": neither},
        "flagged": sum(1 for r in audit if r["needs_rubric_verification"]),
        "perf": perf,
        "judge_cost": judge_cost,
        "total_cost": round(perf["qwen3.5-9b"]["cost"] + perf["qwen3.5-27b"]["cost"] + judge_cost, 3),
    }


def _arch_diagram_svg(compact: bool = False) -> str:
    """Crisp vector SVG diagram: 2 independent branches -> [1] Blind 5-dim -> [2] Lock SHA-256 -> [3] Unblind Diff."""
    h = 262 if compact else 285
    return f"""
<svg width="100%" viewBox="0 0 640 {h}" xmlns="http://www.w3.org/2000/svg" style="display:block;margin:0 auto;">
  <defs>
    <marker id="arr" viewBox="0 0 10 10" refX="8" refY="5" markerWidth="6" markerHeight="6" orient="auto-start-reverse">
      <path d="M 0 1 L 10 5 L 0 9 z" fill="#334155"/>
    </marker>
  </defs>

  <!-- Input -->
  <rect x="155" y="6" width="330" height="34" rx="6" fill="#F1F5F9" stroke="#1E3A5F" stroke-width="1.3"/>
  <text x="320" y="20" text-anchor="middle" font-size="10.5" font-weight="700" fill="#0F172A">Văn bản quy trình đầu vào (Process Text)</text>
  <text x="320" y="33" text-anchor="middle" font-size="8.4" fill="#475569">Cùng prompt tổng quát · Cùng cấu hình cố định · Không tinh chỉnh</text>

  <!-- Split arrows -->
  <path d="M 240 40 L 240 54 L 165 54 L 165 65" fill="none" stroke="#334155" stroke-width="1.2" marker-end="url(#arr)"/>
  <path d="M 400 40 L 400 54 L 475 54 L 475 65" fill="none" stroke="#334155" stroke-width="1.2" marker-end="url(#arr)"/>

  <!-- 9B & 27B -->
  <rect x="45" y="67" width="240" height="38" rx="6" fill="#EFF6FF" stroke="#2563EB" stroke-width="1.3"/>
  <text x="165" y="83" text-anchor="middle" font-size="10.2" font-weight="700" fill="#1D4ED8">Qwen3.5-9B (Mô hình nhỏ chính)</text>
  <text x="165" y="97" text-anchor="middle" font-size="8.3" fill="#334155">Sinh JSON IR (9B) kèm dẫn chứng nguồn</text>

  <rect x="355" y="67" width="240" height="38" rx="6" fill="#F0FDFA" stroke="#0F766E" stroke-width="1.3"/>
  <text x="475" y="83" text-anchor="middle" font-size="10.2" font-weight="700" fill="#0F766E">Qwen3.5-27B (Đối chứng cùng họ)</text>
  <text x="475" y="97" text-anchor="middle" font-size="8.3" fill="#334155">Sinh JSON IR (27B) kèm dẫn chứng nguồn</text>

  <!-- Converge to Step 1 -->
  <path d="M 165 105 L 165 117 L 270 117 L 270 125" fill="none" stroke="#334155" stroke-width="1.2" marker-end="url(#arr)"/>
  <path d="M 475 105 L 475 117 L 370 117 L 370 125" fill="none" stroke="#334155" stroke-width="1.2" marker-end="url(#arr)"/>

  <!-- Step 1: Blind 5-dim -->
  <rect x="30" y="127" width="580" height="44" rx="6" fill="#FFFFFF" stroke="#1E3A5F" stroke-width="1.4"/>
  <rect x="30" y="127" width="128" height="44" rx="5" fill="#1E3A5F"/>
  <text x="94" y="146" text-anchor="middle" font-size="9.2" font-weight="700" fill="#FFFFFF">BƯỚC 1 · ẨN DANH</text>
  <text x="94" y="160" text-anchor="middle" font-size="8" fill="#CBD5E1">Che tên → Mẫu A / B</text>
  <text x="380" y="144" text-anchor="middle" font-size="9.6" font-weight="700" fill="#0F172A">Chấm 5 chiều độc lập cho từng JSON IR (1 lượt chấm duy nhất)</text>
  <text x="380" y="159" text-anchor="middle" font-size="8.2" fill="#475569">Mã (Q1, Q2, Q4) + Văn bản/Chú giải + LLM Judge theo rubric → Trọng tâm Ngữ nghĩa (Q3) &amp; Hành vi (Q5)</text>

  <line x1="320" y1="171" x2="320" y2="184" stroke="#334155" stroke-width="1.2" marker-end="url(#arr)"/>

  <!-- Step 2: Lock SHA-256 -->
  <rect x="95" y="186" width="450" height="28" rx="6" fill="#FEF3C7" stroke="#D97706" stroke-width="1.3"/>
  <text x="320" y="203.5" text-anchor="middle" font-size="9.5" font-weight="700" fill="#92400E">BƯỚC 2 · CỐ ĐỊNH ĐIỂM (Đóng băng điểm &amp; lỗi bằng SHA-256 — không sửa lại)</text>

  <line x1="320" y1="214" x2="320" y2="226" stroke="#334155" stroke-width="1.2" marker-end="url(#arr)"/>

  <!-- Step 3: Unblind Diff -->
  <rect x="55" y="228" width="530" height="30" rx="6" fill="#F8FAFC" stroke="#475569" stroke-width="1.2"/>
  <text x="320" y="246.5" text-anchor="middle" font-size="9.2" fill="#0F172A"><tspan font-weight="700">BƯỚC 3 · MỞ TÊN &amp; KHOANH VÙNG KHÁC BIỆT:</tspan> Dùng 27B chỉ chỗ khác → xác minh lại bằng văn bản &amp; rubric</text>
</svg>
"""


def _construct_and_threshold_svg(m: Dict[str, Any]) -> str:
    """Dual panel SVG for IEEE Figure 2: (Left) 5 BPMN constructs; (Right) F3 gateway threshold Good IR %."""
    s9c = m["s9"]["construct_profile"]
    s27c = m["s27"]["construct_profile"]
    c_items = [
        ("Đa vai trò", s9c["multi_role"]["mean_score"], s27c["multi_role"]["mean_score"]),
        ("Tuần tự", s9c["sequential"]["mean_score"], s27c["sequential"]["mean_score"]),
        ("Rẽ nhánh XOR", s9c["xor"]["mean_score"], s27c["xor"]["mean_score"]),
        ("Vòng lặp", s9c["loop"]["mean_score"], s27c["loop"]["mean_score"]),
        ("Song song AND", s9c["and"]["mean_score"], s27c["and"]["mean_score"]),
    ]

    left_bars = []
    for idx, (lbl, v9, v27) in enumerate(c_items):
        y = 38 + idx * 30
        w9 = (v9 / 5.0) * 165
        w27 = (v27 / 5.0) * 165
        left_bars.append(
            f'<text x="92" y="{y + 13}" text-anchor="end" font-size="8.6" fill="#1E293B" font-weight="600">{lbl}</text>'
            f'<rect x="98" y="{y}" width="165" height="9" rx="2" fill="#F1F5F9"/>'
            f'<rect x="98" y="{y}" width="{w9:.1f}" height="9" rx="2" fill="#2563EB"/>'
            f'<text x="{101 + w9:.1f}" y="{y + 7.8}" font-size="7.8" fill="#1D4ED8" font-weight="700">{v9:.2f}</text>'
            f'<rect x="98" y="{y + 11}" width="165" height="9" rx="2" fill="#F1F5F9"/>'
            f'<rect x="98" y="{y + 11}" width="{w27:.1f}" height="9" rx="2" fill="#0F766E"/>'
            f'<text x="{101 + w27:.1f}" y="{y + 18.8}" font-size="7.8" fill="#0F766E" font-weight="700">{v27:.2f}</text>'
        )

    right_bars = []
    b_x = [368, 456, 544]
    for idx, bk in enumerate(m["f3_buckets"]):
        x = b_x[idx]
        h9 = (bk["g9_pct"] / 100.0) * 115
        h27 = (bk["g27_pct"] / 100.0) * 115
        y_base = 165
        short_lbl = ["F3 ≤ 1 cổng", "2–3 cổng", "F3 ≥ 4 cổng"][idx]
        right_bars.append(
            f'<rect x="{x}" y="{y_base - h9:.1f}" width="26" height="{max(1.5, h9):.1f}" rx="2" fill="#2563EB"/>'
            f'<text x="{x + 13}" y="{y_base - h9 - 4:.1f}" text-anchor="middle" font-size="8" font-weight="700" fill="#1D4ED8">{bk["g9_pct"]}%</text>'
            f'<rect x="{x + 30}" y="{y_base - h27:.1f}" width="26" height="{max(1.5, h27):.1f}" rx="2" fill="#0F766E"/>'
            f'<text x="{x + 43}" y="{y_base - h27 - 4:.1f}" text-anchor="middle" font-size="8" font-weight="700" fill="#0F766E">{bk["g27_pct"]}%</text>'
            f'<text x="{x + 28}" y="{y_base + 13}" text-anchor="middle" font-size="8.2" font-weight="600" fill="#1E293B">{short_lbl}</text>'
            f'<text x="{x + 28}" y="{y_base + 23}" text-anchor="middle" font-size="7.2" fill="#64748B">(n={bk["n"]})</text>'
        )

    return f"""
<svg width="100%" viewBox="0 0 640 200" xmlns="http://www.w3.org/2000/svg" style="display:block;margin:0 auto;">
  <!-- Legend -->
  <rect x="200" y="3" width="10" height="8" rx="1.5" fill="#2563EB"/>
  <text x="214" y="10.5" font-size="8.2" fill="#1E293B" font-weight="600">Qwen3.5-9B (chính)</text>
  <rect x="330" y="3" width="10" height="8" rx="1.5" fill="#0F766E"/>
  <text x="344" y="10.5" font-size="8.2" fill="#1E293B" font-weight="600">Qwen3.5-27B (đối chứng)</text>

  <!-- Panel A title -->
  <text x="160" y="27" text-anchor="middle" font-size="9" font-weight="700" fill="#0F172A">(a) Điểm TB theo 5 Cấu trúc BPMN (Thang 1–5)</text>
  {"".join(left_bars)}

  <!-- Divider -->
  <line x1="322" y1="22" x2="322" y2="192" stroke="#E2E8F0" stroke-width="1"/>

  <!-- Panel B title -->
  <text x="485" y="27" text-anchor="middle" font-size="9" font-weight="700" fill="#0F172A">(b) Tỷ lệ Good IR (≥4, không CE) theo Số cổng F3</text>
  <line x1="350" y1="165" x2="618" y2="165" stroke="#94A3B8" stroke-width="1"/>
  <line x1="350" y1="107.5" x2="618" y2="107.5" stroke="#E2E8F0" stroke-dasharray="3,3" stroke-width="0.8"/>
  <line x1="350" y1="50" x2="618" y2="50" stroke="#E2E8F0" stroke-dasharray="3,3" stroke-width="0.8"/>
  <text x="346" y="168" text-anchor="end" font-size="7.2" fill="#64748B">0%</text>
  <text x="346" y="110" text-anchor="end" font-size="7.2" fill="#64748B">50%</text>
  <text x="346" y="53" text-anchor="end" font-size="7.2" fill="#64748B">100%</text>
  {"".join(right_bars)}
</svg>
"""


def _errors_svg(m: Dict[str, Any]) -> str:
    """Compact grouped bar chart for CE1-CE8 (Figure 3)."""
    codes = [f"CE{i}" for i in range(1, 9)]
    short = ["Thiếu HĐ", "Sai thứ tự", "Sai XOR", "Sai AND", "Thiếu ĐK", "Sai lặp", "Sai kết thúc", "Sai vai trò"]
    max_v = max(1, max(m["ce9_inst"].values() or [1]))
    bars = []
    for idx, code in enumerate(codes):
        x = 46 + idx * 72
        v9 = m["ce9_inst"][code]
        v27 = m["ce27_inst"][code]
        h9 = (v9 / max_v) * 95
        h27 = (v27 / max_v) * 95
        yb = 122
        bars.append(
            f'<rect x="{x}" y="{yb - h9:.1f}" width="20" height="{max(1, h9):.1f}" rx="2" fill="#DC2626"/>'
            f'<text x="{x + 10}" y="{yb - h9 - 3:.1f}" text-anchor="middle" font-size="8" font-weight="700" fill="#B91C1C">{v9}</text>'
            f'<rect x="{x + 23}" y="{yb - h27:.1f}" width="20" height="{max(1, h27):.1f}" rx="2" fill="#64748B"/>'
            f'<text x="{x + 33}" y="{yb - h27 - 3:.1f}" text-anchor="middle" font-size="8" font-weight="700" fill="#475569">{v27}</text>'
            f'<text x="{x + 21}" y="{yb + 12}" text-anchor="middle" font-size="8.2" font-weight="700" fill="#0F172A">{code}</text>'
            f'<text x="{x + 21}" y="{yb + 22}" text-anchor="middle" font-size="7" fill="#64748B">{short[idx]}</text>'
        )
    return f"""
<svg width="100%" viewBox="0 0 640 152" xmlns="http://www.w3.org/2000/svg" style="display:block;margin:0 auto;">
  <rect x="200" y="3" width="10" height="8" rx="1.5" fill="#DC2626"/>
  <text x="214" y="10.5" font-size="8.2" fill="#1E293B" font-weight="600">Qwen3.5-9B (Tổng: {sum(m["ce9_inst"].values())} lượt)</text>
  <rect x="355" y="3" width="10" height="8" rx="1.5" fill="#64748B"/>
  <text x="369" y="10.5" font-size="8.2" fill="#1E293B" font-weight="600">Qwen3.5-27B (Tổng: {sum(m["ce27_inst"].values())} lượt)</text>
  <line x1="34" y1="122" x2="622" y2="122" stroke="#94A3B8" stroke-width="1"/>
  <line x1="34" y1="74.5" x2="622" y2="74.5" stroke="#E2E8F0" stroke-dasharray="3,3" stroke-width="0.8"/>
  <line x1="34" y1="27" x2="622" y2="27" stroke="#E2E8F0" stroke-dasharray="3,3" stroke-width="0.8"/>
  {"".join(bars)}
</svg>
"""


def build_cover_insert_html(m: Dict[str, Any]) -> str:
    """1-Page A4 Cover Insert: ~60% simple narrative intro + ~40% Architecture & Anti-Bias Diagram."""
    return f"""<!DOCTYPE html>
<html lang="vi">
<head>
<meta charset="UTF-8">
<title>Trang lồng Giới thiệu — Xây dựng Khung Đánh giá Mô hình Ngôn ngữ Nhỏ trong Text-to-BPMN</title>
<style>
  @page {{
    size: A4 portrait;
    margin: 12mm 15mm 11mm 15mm;
  }}
  * {{ box-sizing: border-box; }}
  body {{
    font-family: -apple-system, BlinkMacSystemFont, "Helvetica Neue", Arial, sans-serif;
    color: #0F172A;
    margin: 0;
    padding: 0;
    -webkit-print-color-adjust: exact;
    print-color-adjust: exact;
  }}
  .page {{
    display: flex;
    flex-direction: column;
    justify-content: space-between;
    height: 273mm;
  }}

  /* Top ~60%: Simple, spacious intro */
  .top-section {{
    flex: 0 0 auto;
  }}
  .kicker {{
    font-size: 7.6pt;
    text-transform: uppercase;
    letter-spacing: 0.09em;
    color: #2563EB;
    font-weight: 700;
    margin-bottom: 4px;
  }}
  h1 {{
    font-size: 16pt;
    line-height: 1.22;
    font-weight: 700;
    color: #0F172A;
    margin: 0 0 5px 0;
  }}
  .subtitle {{
    font-size: 10.2pt;
    font-weight: 500;
    color: #1E3A5F;
    margin: 0 0 11px 0;
    padding-bottom: 8px;
    border-bottom: 2px solid #1E3A5F;
  }}
  .intro-body p {{
    font-size: 9.5pt;
    line-height: 1.48;
    color: #1E293B;
    margin: 0 0 8.5px 0;
    text-align: justify;
  }}
  .intro-body code {{
    font-family: "SFMono-Regular", Menlo, Consolas, monospace;
    font-size: 8.5pt;
    background: #F1F5F9;
    padding: 0.5px 3px;
    border-radius: 2px;
  }}
  .question-highlight {{
    color: #1D4ED8;
    font-weight: 700;
  }}

  /* Bottom ~40%: Architecture & Anti-bias */
  .bottom-section {{
    margin-top: 4px;
    padding-top: 9px;
    border-top: 1.5px solid #CBD5E1;
  }}
  .sec-heading {{
    font-size: 10.4pt;
    font-weight: 700;
    color: #1E3A5F;
    border-left: 4px solid #2563EB;
    padding-left: 8px;
    margin: 0 0 7px 0;
  }}
  .diagram-card {{
    background: #FFFFFF;
    border: 1px solid #E2E8F0;
    border-radius: 7px;
    padding: 7px 8px 5px 8px;
    margin-bottom: 7px;
  }}
  .notes-row {{
    display: grid;
    grid-template-columns: repeat(3, 1fr);
    gap: 7px;
    margin-top: 4px;
  }}
  .note-box {{
    background: #F8FAFC;
    border: 1px solid #E2E8F0;
    border-top: 2.5px solid #1E3A5F;
    border-radius: 5px;
    padding: 6px 8px;
    font-size: 7.9pt;
    line-height: 1.35;
    color: #334155;
  }}
  .note-title {{
    display: block;
    color: #0F172A;
    font-size: 8.2pt;
    font-weight: 700;
    margin-bottom: 2px;
  }}
  .note-box code {{
    font-family: "SFMono-Regular", Menlo, Consolas, monospace;
    font-size: 7.4pt;
    background: #E2E8F0;
    padding: 0.5px 2.5px;
    border-radius: 2px;
  }}
  .footer {{
    margin-top: 7px;
    padding-top: 5px;
    border-top: 1px solid #E2E8F0;
    display: flex;
    justify-content: space-between;
    font-size: 7.3pt;
    color: #64748B;
  }}
</style>
</head>
<body>
<div class="page">
  <div class="top-section">
    <div class="kicker">Tài liệu Giới thiệu Nghiên cứu · Trang lồng A4</div>
    <h1>Xây dựng Khung Đánh giá cho Mô hình Ngôn ngữ Nhỏ trong Chuyển đổi Văn bản thành BPMN</h1>
    <div class="subtitle">Mô hình nhỏ đáp ứng tác vụ đến đâu, và trường hợp nào cần kiểm tra kỹ hơn?</div>

    <div class="intro-body">
      <p>Khi tự triển khai mô hình ngôn ngữ để xử lý tài liệu nội bộ, tổ chức phải cân nhắc giữa chất lượng và chi phí. Mô hình lớn thường cần nhiều bộ nhớ GPU và tài nguyên tính toán hơn. <span class="question-highlight">Mô hình nhỏ đáp ứng tác vụ đến đâu, và trường hợp nào cần kiểm tra kỹ hơn?</span></p>

      <p>Đề tài khảo sát câu hỏi này qua bài toán chuyển đổi văn bản thành mô hình quy trình chuẩn BPMN 2.0 (<strong>Text-to-BPMN</strong>). Chẳng hạn, văn bản yêu cầu kiểm tra giấy tờ và lệ phí <em>song song</em> trước khi phê duyệt. Sơ đồ sinh ra có thể nhận diện đúng hai bước và hợp lệ hoàn toàn về kỹ thuật nhưng vẫn <strong>sai hành vi</strong> nếu xếp chúng chạy nối tiếp.</p>

      <p>Khung đánh giá dùng <strong>Qwen3.5-9B</strong> làm đối tượng chính và <strong>Qwen3.5-27B</strong> làm đối chứng cùng họ. Cả hai chạy không tinh chỉnh, dùng cùng văn bản và cấu hình, rồi sinh <strong>cấu trúc JSON trung gian (IR)</strong> có dẫn chứng nguồn (phần dịch từ JSON IR sang BPMN 2.0 XML được tách thành mô-đun mã kiểm thử độc lập). Khung xét năm chiều gồm tính hợp lệ kỹ thuật, cú pháp đồ thị, ngữ nghĩa, tính dễ đọc – dễ hiểu (<em>Pragmatic</em>) và hành vi. Hai kết quả chính là <strong>độ đúng ngữ nghĩa</strong> và <strong>độ đúng hành vi theo văn bản</strong>, được chấm bằng mã, đối chiếu văn bản hoặc chú giải, và <strong>mô hình chấm điểm ẩn danh (LLM Judge)</strong> theo rubric.</p>

      <p>Để chống thiên lệch, hai bản JSON IR được che tên mô hình và <strong>chấm 5 chiều độc lập</strong> trong một lượt duy nhất, sau đó <strong>cố định điểm</strong> bằng mã kiểm toàn vẹn SHA-256. Chỉ sau khi cố định điểm, JSON IR của 27B mới được đối chiếu với 9B để <strong>khoanh vùng khác biệt cần xác minh</strong> bằng văn bản nguồn và rubric.</p>

      <p>Khung đã được chạy thử hoàn chỉnh trên <strong>45 văn bản PET v1.1 có chú giải</strong> trước khi mở rộng sang tập chính độc lập. Kết quả cho thấy 9B xử lý tuần tự, <code>XOR</code>, <code>AND</code>, vòng lặp và đa vai trò đến đâu, chất lượng thay đổi thế nào theo độ phức tạp và lỗi nào thường gặp — cung cấp <strong>căn cứ rõ ràng về chất lượng để lựa chọn mô hình triển khai nội bộ</strong>.</p>
    </div>
  </div>

  <div class="bottom-section">
    <div class="sec-heading">Khung Đánh giá &amp; Cơ chế Chống Thiên lệch</div>
    <div class="diagram-card">
      {_arch_diagram_svg(compact=True)}
    </div>
    <div class="notes-row">
      <div class="note-box">
        <span class="note-title">Vùng 9B đáp ứng tốt (N = 45 PET)</span>
        Khi ít cổng (<code>F3 ≤ 1</code>) hoặc văn bản ngắn (<code>≤ 80 từ</code>), 9B đạt <b>75%–77% Good IR</b>, ngang/nhỉnh hơn 27B với chi phí thấp hơn <b>10.6×</b>.
      </div>
      <div class="note-box">
        <span class="note-title">Trường hợp cần kiểm tra kỹ</span>
        Khi có từ 4 cổng trở lên (<code>F3 ≥ 4</code>), 9B đạt <b>0% Good IR</b>; yếu nhất ở cấu trúc <b>song song AND</b> (1.89 vs 3.80) và rẽ nhánh XOR.
      </div>
      <div class="note-box">
        <span class="note-title">Vai trò thực sự của 27B</span>
        Không coi 27B là đáp án chuẩn tuyệt đối (có 2/45 ca chỉ 9B đạt chuẩn); 27B chỉ giúp khoanh vùng khác biệt <em>sau khi cố định điểm</em>.
      </div>
    </div>
    <div class="footer">
      <span>Khung Đánh giá Text-to-BPMN · Qwen3.5-9B vs Qwen3.5-27B · Chấm ẩn danh: Gemini 3.8 Flash (medium)</span>
      <span>SHA-256 cố định điểm: {m['sha'][:12]}...</span>
    </div>
  </div>
</div>
</body>
</html>
"""


def build_ieee_paper_html(m: Dict[str, Any]) -> str:
    """Publication-grade IEEE Two-Column Conference Paper (target 6-7 pages, <= 8 pages)."""
    s9, s27 = m["s9"], m["s27"]
    n = m["n"]
    p9, p27 = m["perf"]["qwen3.5-9b"], m["perf"]["qwen3.5-27b"]
    mx = m["matrix_2x2"]
    sha_short = m["sha"][:14] + "..." + m["sha"][-6:]

    # Build Spearman rows
    sp_rows = []
    for code in ["F1", "F2", "F3", "F4", "F5", "F6"]:
        c = m["corr"][code]
        r9_3, ci9_3 = c["qwen3.5-9b"]["q3"]["rho"], c["qwen3.5-9b"]["q3"]["ci"]
        r9_5, ci9_5 = c["qwen3.5-9b"]["q5"]["rho"], c["qwen3.5-9b"]["q5"]["ci"]
        r27_3, ci27_3 = c["qwen3.5-27b"]["q3"]["rho"], c["qwen3.5-27b"]["q3"]["ci"]
        r27_5, ci27_5 = c["qwen3.5-27b"]["q5"]["rho"], c["qwen3.5-27b"]["q5"]["ci"]
        b3 = "font-weight:700;color:#B91C1C;" if r9_3 <= -0.60 else ""
        b5 = "font-weight:700;color:#B91C1C;" if r9_5 <= -0.60 else ""
        sp_rows.append(
            f"<tr><td><b>{code}</b> — {html.escape(c['label'])}</td>"
            f'<td class="num" style="{b3}">{r9_3:+.3f} <span class="ci">[{ci9_3[0]:.2f},{ci9_3[1]:.2f}]</span></td>'
            f'<td class="num" style="{b5}">{r9_5:+.3f} <span class="ci">[{ci9_5[0]:.2f},{ci9_5[1]:.2f}]</span></td>'
            f'<td class="num">{r27_3:+.3f} <span class="ci">[{ci27_3[0]:.2f},{ci27_3[1]:.2f}]</span></td>'
            f'<td class="num">{r27_5:+.3f} <span class="ci">[{ci27_5[0]:.2f},{ci27_5[1]:.2f}]</span></td></tr>'
        )

    # Build threshold bucket rows
    def b_tr(grp, items):
        res = []
        for i, bk in enumerate(items):
            gcell = f'<td rowspan="{len(items)}" style="font-weight:700;background:#F8FAFC;">{grp}</td>' if i == 0 else ""
            cls = "row-green" if bk["g9_pct"] >= 65 else ("row-red" if bk["g9_pct"] <= 15 and bk["g27_pct"] <= 20 else "")
            res.append(
                f'<tr class="{cls}">{gcell}<td>{html.escape(bk["label"])}</td>'
                f'<td class="num">{bk["n"]}</td>'
                f'<td class="num">{bk["q3_9"]:.2f} / {bk["q5_9"]:.2f}</td>'
                f'<td class="num"><b>{bk["g9_pct"]}%</b> ({bk["g9"]}/{bk["n"]})</td>'
                f'<td class="num">{bk["q3_27"]:.2f} / {bk["q5_27"]:.2f}</td>'
                f'<td class="num"><b>{bk["g27_pct"]}%</b> ({bk["g27"]}/{bk["n"]})</td></tr>'
            )
        return "".join(res)

    thresh_rows = (
        b_tr("F3 · Cổng", m["f3_buckets"])
        + b_tr("F1 · Độ dài", m["f1_buckets"])
        + b_tr("F2 · Hoạt động", m["f2_buckets"])
    )

    # Build CE table rows
    ce_meta = [
        ("CE1", "Thiếu hoạt động bắt buộc", "Ngữ nghĩa"),
        ("CE2", "Sai thứ tự hoạt động", "Ngữ nghĩa / Hành vi"),
        ("CE3", "Sai cấu trúc rẽ nhánh XOR", "Ngữ nghĩa / Hành vi"),
        ("CE4", "Sai cấu trúc song song AND", "Ngữ nghĩa / Hành vi"),
        ("CE5", "Thiếu điều kiện quan trọng", "Ngữ nghĩa"),
        ("CE6", "Sai điều kiện lặp / thoát lặp", "Hành vi"),
        ("CE7", "Sai hành vi kết thúc", "Hành vi"),
        ("CE8", "Sai vai trò đổi nghiệp vụ", "Ngữ nghĩa"),
    ]
    ce_rows = []
    for code, desc, dim in ce_meta:
        i9, d9 = m["ce9_inst"][code], m["ce9_doc"][code]
        i27, d27 = m["ce27_inst"][code], m["ce27_doc"][code]
        red = f"-{round((1 - i27 / i9) * 100)}%" if i9 > 0 else "—"
        ce_rows.append(
            f"<tr><td><b>{code}</b></td><td>{desc}</td><td class='muted'>{dim}</td>"
            f'<td class="num"><b>{i9}</b> ({d9}/{n})</td>'
            f'<td class="num">{i27} ({d27}/{n})</td>'
            f'<td class="num">{red}</td></tr>'
        )
    tot9, tot27 = sum(m["ce9_inst"].values()), sum(m["ce27_inst"].values())
    ce_rows.append(
        f'<tr style="border-top:1.5px solid #0F172A;font-weight:700;background:#F8FAFC;">'
        f'<td colspan="3">Tổng số lượt lỗi nghiêm trọng (N = {n})</td>'
        f'<td class="num">{tot9} lượt</td><td class="num">{tot27} lượt</td>'
        f'<td class="num">-{round((1 - tot27 / max(1, tot9)) * 100)}%</td></tr>'
    )

    return f"""<!DOCTYPE html>
<html lang="vi">
<head>
<meta charset="UTF-8">
<title>Xây dựng Khung Đánh giá cho Mô hình Ngôn ngữ Nhỏ trong Chuyển đổi Văn bản thành BPMN</title>
<style>
  @page {{
    size: A4 portrait;
    margin: 15mm 14mm 16mm 14mm;
    @top-left {{
      content: "BÁO CÁO CHUYÊN ĐỀ NGHIÊN CỨU — ĐỊNH DẠNG HỘI NGHỊ IEEE";
      font-family: -apple-system, Arial, sans-serif;
      font-size: 7pt;
      color: #64748B;
      letter-spacing: 0.04em;
    }}
    @top-right {{
      content: counter(page);
      font-family: -apple-system, Arial, sans-serif;
      font-size: 7.5pt;
      color: #334155;
      font-weight: 600;
    }}
  }}
  @page :first {{
    @top-left {{ content: "BÁO CÁO CHUYÊN ĐỀ NGHIÊN CỨU — ĐỊNH DẠNG HỘI NGHỊ IEEE"; }}
    @top-right {{ content: "1"; }}
  }}
  * {{ box-sizing: border-box; }}
  body {{
    font-family: Georgia, "Times New Roman", serif;
    color: #0F172A;
    font-size: 9.1pt;
    line-height: 1.42;
    margin: 0;
    padding: 0;
    -webkit-print-color-adjust: exact;
    print-color-adjust: exact;
  }}

  /* IEEE Title Block (full width) */
  .title-block {{
    text-align: center;
    padding-bottom: 10px;
    margin-bottom: 10px;
    border-bottom: 1px solid #CBD5E1;
  }}
  .title-vi {{
    font-size: 16.5pt;
    font-weight: 700;
    line-height: 1.22;
    margin: 0 0 4px 0;
    color: #0F172A;
  }}
  .title-en {{
    font-size: 10.2pt;
    font-style: italic;
    color: #334155;
    margin: 0 0 5px 0;
  }}
  .title-sub {{
    font-family: -apple-system, Arial, sans-serif;
    font-size: 8.4pt;
    color: #1E3A5F;
    font-weight: 600;
    margin: 0;
  }}

  /* Two-column IEEE body */
  .ieee-body {{
    column-count: 2;
    column-gap: 6.5mm;
    column-fill: balance;
  }}

  .abstract-box {{
    margin-bottom: 9px;
    font-size: 8.6pt;
    line-height: 1.4;
    text-align: justify;
  }}
  .keywords {{
    font-size: 8.3pt;
    margin-bottom: 10px;
    color: #1E293B;
  }}

  h2 {{
    font-family: Georgia, "Times New Roman", serif;
    font-size: 9.6pt;
    font-weight: 700;
    text-transform: uppercase;
    text-align: center;
    letter-spacing: 0.03em;
    color: #0F172A;
    margin: 11px 0 5px 0;
    break-after: avoid;
    page-break-after: avoid;
  }}
  h3 {{
    font-family: Georgia, "Times New Roman", serif;
    font-size: 9pt;
    font-weight: 700;
    font-style: italic;
    color: #1E3A5F;
    margin: 8px 0 3px 0;
    break-after: avoid;
    page-break-after: avoid;
  }}
  p {{
    margin: 0 0 6px 0;
    text-align: justify;
    hyphens: auto;
  }}
  ul, ol {{
    margin: 2px 0 7px 0;
    padding-left: 15px;
    text-align: justify;
  }}
  li {{ margin-bottom: 3.5px; }}
  code {{
    font-family: "SFMono-Regular", Menlo, Consolas, monospace;
    font-size: 7.7pt;
    background: #F1F5F9;
    padding: 0.5px 3px;
    border-radius: 2px;
  }}

  /* Full-width spans for figures & large tables */
  .span-all {{
    column-span: all;
    margin: 9px 0 10px 0;
    break-inside: avoid;
    page-break-inside: avoid;
  }}
  .keep-together {{
    break-inside: avoid;
    page-break-inside: avoid;
  }}

  /* IEEE Tables */
  .tbl-cap {{
    font-family: -apple-system, Arial, sans-serif;
    font-size: 8pt;
    font-weight: 700;
    text-align: center;
    color: #0F172A;
    margin: 0 0 4px 0;
    text-transform: uppercase;
    letter-spacing: 0.02em;
  }}
  .fig-cap {{
    font-family: -apple-system, Arial, sans-serif;
    font-size: 7.9pt;
    text-align: center;
    color: #334155;
    margin: 4px 0 0 0;
  }}
  table {{
    width: 100%;
    border-collapse: collapse;
    font-family: -apple-system, BlinkMacSystemFont, "Helvetica Neue", Arial, sans-serif;
    font-size: 7.6pt;
    line-height: 1.3;
    border-top: 1.5px solid #0F172A;
    border-bottom: 1.5px solid #0F172A;
    margin-bottom: 4px;
  }}
  thead th {{
    background: #F1F5F9;
    color: #0F172A;
    font-weight: 700;
    text-align: left;
    padding: 4px 5px;
    border-bottom: 1px solid #0F172A;
    font-size: 7.4pt;
  }}
  thead th.num {{ text-align: center; }}
  tbody td {{
    padding: 3.5px 5px;
    border-bottom: 0.5px solid #E2E8F0;
    vertical-align: middle;
  }}
  td.num {{ text-align: center; font-variant-numeric: tabular-nums; }}
  .ci {{ font-size: 6.7pt; color: #64748B; }}
  .muted {{ color: #64748B; font-size: 7.2pt; }}
  tr.row-green {{ background: #F0FDF4; }}
  tr.row-red {{ background: #FEF2F2; }}

  .fig-frame {{
    border: 0.8px solid #CBD5E1;
    border-radius: 5px;
    padding: 7px 8px 6px 8px;
    background: #FFFFFF;
  }}

  .case-box {{
    font-family: -apple-system, Arial, sans-serif;
    background: #F8FAFC;
    border: 0.8px solid #CBD5E1;
    border-left: 3px solid #1E3A5F;
    border-radius: 3px;
    padding: 6px 8px;
    margin: 6px 0 8px 0;
    font-size: 7.8pt;
    line-height: 1.38;
    break-inside: avoid;
  }}
  .case-box b {{ color: #0F172A; }}

  .repro-box {{
    font-family: -apple-system, Arial, sans-serif;
    background: #EFF6FF;
    border: 0.8px solid #BFDBFE;
    border-left: 3px solid #2563EB;
    border-radius: 3px;
    padding: 6px 8px;
    margin: 6px 0 8px 0;
    font-size: 7.7pt;
    line-height: 1.38;
    break-inside: avoid;
  }}

  .refs {{
    font-size: 7.8pt;
    line-height: 1.35;
  }}
  .refs p {{
    margin: 0 0 4px 0;
    padding-left: 16px;
    text-indent: -16px;
    text-align: left;
  }}
</style>
</head>
<body>

<div class="title-block">
  <div class="title-vi">Xây dựng Khung Đánh giá cho Mô hình Ngôn ngữ Nhỏ trong Chuyển đổi Văn bản thành BPMN</div>
  <div class="title-en">Building an Evaluation Framework for Small Language Models in Text-to-BPMN Generation</div>
  <div class="title-sub">Giao thức Đánh giá Độ đúng Ngữ nghĩa &amp; Hành vi và Thực nghiệm trên 45 Văn bản PET v1.1 (Qwen3.5-9B / Qwen3.5-27B)</div>
</div>

<div class="ieee-body">

  <div class="abstract-box">
    <b><i>Tóm tắt</i>—</b> Khi tự triển khai mô hình ngôn ngữ để xử lý tài liệu nội bộ, tổ chức phải cân nhắc giữa chất lượng đầu ra và chi phí hạ tầng như bộ nhớ GPU và thời gian phản hồi. Câu hỏi thực tiễn đặt ra là: <i>mô hình ngôn ngữ nhỏ đáp ứng tác vụ đến đâu, và trường hợp nào cần kiểm tra kỹ hơn?</i> Nghiên cứu này xây dựng khung đánh giá cho bài toán chuyển đổi văn bản mô tả quy trình thành mô hình BPMN 2.0 (Text-to-BPMN) — nơi một sơ đồ có thể hợp lệ kỹ thuật nhưng vẫn sai hành vi nghiệp vụ (ví dụ xếp nối tiếp hai bước phải làm song song). Khung sử dụng <b>Qwen3.5-9B</b> làm mô hình chính và <b>Qwen3.5-27B</b> làm đối chứng cùng họ; cả hai chạy không tinh chỉnh với cùng prompt và cấu hình, sinh <b>cấu trúc JSON trung gian (IR)</b> có dẫn chứng nguồn, trong khi việc dịch sang BPMN 2.0 XML được tách thành mô-đun mã kiểm thử độc lập bằng <i>unit test</i>. Kế thừa SEQUAL/SIQ, BEF4LLM, benchmark của Kourani et al. và lý thuyết <i>Workflow Soundness</i>, khung chấm trực tiếp JSON IR trên 5 chiều (Q1–Q5) với hai kết quả chính là <b>độ đúng ngữ nghĩa (Q3)</b> và <b>độ đúng hành vi theo văn bản (Q5)</b>, kết hợp 8 lỗi nghiêm trọng (CE1–CE8) và nhãn <b>chưa đủ căn cứ kết luận (<code>Uncertain</code>)</b>. Nhằm chống thiên lệch, hai JSON IR được ẩn danh, chấm độc lập bằng mã, đối chiếu chú giải và <b>mô hình chấm điểm ẩn danh (LLM Judge)</b> (<code>Gemini 3.8 Flash</code>, <i>medium reasoning</i>), sau đó <b>cố định điểm</b> bằng SHA-256 trước khi dùng 27B khoanh vùng khác biệt. Kết quả trên trọn bộ <b>45 văn bản PET v1.1</b> (90 bản JSON IR) cho thấy 9B đạt <b>75%–77% Good IR</b> ở quy trình ít cổng (<code>F3 ≤ 1</code>) hoặc ngắn (<code>≤ 80</code> từ) — ngang/nhỉnh hơn 27B với chi phí thấp hơn <b>10.6 lần</b> và nhanh hơn <b>10.3 lần</b> — nhưng tụt xuống <b>0%</b> khi có <code>F3 ≥ 4</code> cổng và yếu nhất ở cấu trúc song song <code>AND</code> (1.89 vs 3.80).
  </div>

  <div class="keywords">
    <b><i>Từ khóa</i>—</b> Quản trị Quy trình Nghiệp vụ (BPM), Text-to-BPMN, Mô hình Ngôn ngữ Nhỏ (SLM), Cấu trúc JSON Trung gian (IR), Khung Đánh giá Chống Thiên lệch, Phân loại Lỗi.
  </div>

  <h2>I. Giới thiệu</h2>
  <p>Khi tự triển khai mô hình ngôn ngữ để xử lý tài liệu nội bộ, mọi tổ chức đều phải cân đối giữa <b>chất lượng</b> và <b>chi phí</b>. Các mô hình lớn đòi hỏi bộ nhớ GPU lớn, tốc độ phản hồi chậm hơn và chi phí vận hành cao, trong khi <b>mô hình ngôn ngữ nhỏ (SLM)</b> chạy gọn nhẹ trên hạ tầng sẵn có và giúp kiểm soát dữ liệu nội bộ. Tuy nhiên, để quyết định triển khai một cách có căn cứ, tổ chức cần lời giải rõ ràng cho câu hỏi: <b>mô hình nhỏ đáp ứng tác vụ đến đâu, và trường hợp nào cần kiểm tra kỹ hơn?</b></p>

  <p>Đề tài khảo sát câu hỏi trên qua bài toán <b>Text-to-BPMN</b> — chuyển đổi văn bản mô tả quy trình nghiệp vụ sang sơ đồ chuẩn BPMN 2.0 (gồm hoạt động, vai trò, rẽ nhánh, song song và vòng lặp). Thách thức cốt lõi của bài toán là <i>đúng kỹ thuật không đồng nghĩa với đúng nghiệp vụ</i>. Chẳng hạn, văn bản yêu cầu <i>“kiểm tra giấy tờ và kiểm tra lệ phí <b>song song</b> trước khi phê duyệt”</i>. Nếu mô hình xếp hai bước này chạy <b>nối tiếp</b>, sơ đồ vẫn đủ tên bước và đúng luật đồ thị nhưng đã <b>sai hành vi thực thi</b>.</p>

  <p>Nhiều nghiên cứu gần đây cho thấy mô hình lớn và mô hình nhỏ đã tinh chỉnh (<i>fine-tuning</i>) có thể sinh BPMN tốt nhờ biểu diễn trung gian [2]–[4]. Dù vậy, trong triển khai thực tế, nhiều tổ chức muốn dùng ngay mô hình nhỏ sẵn có với prompt tổng quát mà <b>không tinh chỉnh</b>. Mặt khác, khi đánh giá đầu ra bằng mô hình ngôn ngữ khác (<i>LLM-as-a-Judge</i>), thiên lệch quy mô hoặc thiên lệch khi nhìn hai bản cùng lúc có thể làm sai lệch kết luận [10].</p>

  <p>Báo cáo này tập trung <b>xây dựng và kiểm chứng một khung đánh giá minh bạch, tái lập được cho mô hình ngôn ngữ nhỏ trong Text-to-BPMN</b> nhằm trả lời câu hỏi trọng tâm (<b>RQ1</b>): <i>Những đặc trưng cấu trúc và mức độ phức tạp nào của quy trình gắn với năng lực và giới hạn của mô hình nhỏ không tinh chỉnh?</i> Ba đóng góp chính của báo cáo gồm:</p>
  <ul>
    <li><b>D1 — Pipeline JSON IR tách biệt khỏi XML và đối chứng cùng họ:</b> Dùng cặp <code>Qwen3.5-9B</code> (chính) và <code>Qwen3.5-27B</code> (đối chứng) cùng cấu hình không tinh chỉnh sinh JSON IR có dẫn chứng nguồn; tách bộ dịch BPMN XML thành mô-đun kiểm thử độc lập bằng <i>unit test</i>.</li>
    <li><b>D2 — Khung đánh giá 5 chiều chống thiên lệch và bảng 8 lỗi:</b> Chấm trực tiếp JSON IR (trọng tâm <code>Q3</code> ngữ nghĩa, <code>Q5</code> hành vi), áp dụng quy trình 3 bước <i>ẩn danh → cố định điểm SHA-256 → mở tên khoanh vùng khác biệt</i>, cùng mã lỗi <code>CE1–CE8</code> và trạng thái <code>Uncertain</code>.</li>
    <li><b>D3 — Thực nghiệm đầy đủ trên 45 văn bản PET v1.1 và mã nguồn tái lập mở:</b> Xác định rõ hồ sơ năng lực, 3 vùng ngưỡng vận hành, bản đồ lỗi đặc trưng và cung cấp lệnh kiểm tra tái lập ngoại tuyến không cần API key.</li>
  </ul>

  <h2>II. Nghiên cứu Liên quan và Cơ sở Khoa học</h2>
  <h3>A. Chuyển đổi Văn bản thành BPMN bằng Mô hình Ngôn ngữ</h3>
  <p>Kourani et al. [2] xây dựng benchmark đánh giá 16 LLM trên 20 quy trình, nhấn mạnh cần xét cả luồng điều khiển lẫn sự phù hợp hành vi. Hörner, Möller và Reichert [3] giới thiệu hệ thống hội thoại <i>BPMNGen</i> đánh giá chất lượng ngữ nghĩa và độ dễ hiểu, chỉ ra rằng LLM làm tốt quy trình đơn giản và trung bình nhưng suy giảm mạnh khi độ phức tạp cấu trúc tăng cao. Với mô hình nhỏ, Soliman et al. [4] (<i>Size matters less</i>) chứng minh mô hình nhỏ được <i>fine-tune</i> kết hợp định dạng trung gian (Graphviz DOT → BPMN XML bằng Python) đạt tốc độ nhanh gấp 6–11 lần và độ chính xác cấu trúc cao. Khoảng trống còn bỏ ngỏ là <b>đánh giá năng lực thực chất của mô hình nhỏ khi không fine-tune</b> bằng một khung đo công bằng, kiểm soát được thiên lệch.</p>

  <h3>B. Cơ sở Khoa học của Khung Đánh giá</h3>
  <p>Khung đánh giá kế thừa có chọn lọc năm nền tảng khoa học đã được kiểm chứng:</p>
  <ul>
    <li><b>SEQUAL / SIQ (Krogstie [7]):</b> Tách bạch chất lượng cú pháp, ngữ nghĩa và <b>tính dễ đọc – dễ hiểu (<i>Pragmatic</i>)</b>, làm cơ sở lý luận phân biệt lỗi kỹ thuật với lỗi nghiệp vụ.</li>
    <li><b>BEF4LLM (Lauer et al. [5]):</b> Đề xuất khung 4 chiều (Validity, Syntactic, Pragmatic, Semantic) gồm 39 chỉ số; đồng thời chỉ ra rằng <i>mô hình lớn hơn không mặc nhiên luôn tốt hơn</i>. Báo cáo kế thừa cấu trúc 4 chiều này để chọn lọc phép đo trực tiếp trên JSON IR, không tuyên bố cài đủ 39 chỉ số gốc.</li>
    <li><b>Workflow Soundness (van der Aalst et al. [6]):</b> Cung cấp chuẩn toán học về tính đúng đắn hình thức (khả năng hoàn thành, không <i>deadlock</i>, không bước chết), giúp báo cáo phân biệt rõ <b>độ đúng hành vi theo văn bản (<i>Fidelity</i>)</b> với <b>tính đúng đắn hình thức (<i>Soundness</i>)</b>.</li>
    <li><b>Kiểm soát thiên lệch LLM-as-a-Judge (Zheng et al. [10]):</b> Làm tiền đề cho cơ chế chấm ẩn danh tách rời từng bản và <b>cố định điểm</b> trước khi đối chiếu 9B–27B.</li>
    <li><b>Lựa chọn mô hình theo chất lượng – chi phí [8], [9]:</b> Các nghiên cứu như FrugalGPT và RouteLLM đặt bối cảnh ứng dụng thực tế cho việc tìm ngưỡng năng lực giữa mô hình nhỏ và mô hình lớn trong triển khai nội bộ.</li>
  </ul>

  <h3>C. Ba Câu hỏi Phân tích (RQ1.1 – RQ1.3)</h3>
  <ul>
    <li><b>RQ1.1 (Hồ sơ năng lực):</b> 9B xử lý <i>tuần tự, XOR, AND, vòng lặp, đa vai trò</i> đến đâu so với 27B?</li>
    <li><b>RQ1.2 (Ngưỡng độ phức tạp):</b> Chất lượng 9B và 27B biến đổi thế nào theo 6 đặc trưng <code>F1–F6</code>?</li>
    <li><b>RQ1.3 (Phân bố lỗi):</b> Những lỗi nghiêm trọng nào (<code>CE1–CE8</code>) phổ biến nhất ở 9B và thay đổi ra sao trên 27B?</li>
  </ul>

  <!-- FIGURE 1: Full-width architecture -->
  <div class="span-all">
    <div class="fig-frame">
      {_arch_diagram_svg(compact=False)}
    </div>
    <div class="fig-cap"><b>Hình 1.</b> Kiến trúc khung đánh giá hai nhánh độc lập (Qwen3.5-9B vs Qwen3.5-27B) và quy trình chống thiên lệch 3 bước: [1] Ẩn danh &amp; chấm 5 chiều độc lập → [2] Cố định điểm bằng SHA-256 → [3] Mở tên &amp; khoanh vùng khác biệt.</div>
  </div>

  <h2>III. Kiến trúc Khung Đánh giá và JSON IR</h2>
  <h3>A. Cặp Mô hình Cùng họ và Chuẩn hóa Cấu hình</h3>
  <p>Để kiểm soát biến nhiễu về kiến trúc và dữ liệu huấn luyện trước, khung dùng cặp cùng họ <b>Qwen3.5</b>: <code>qwen/qwen3.5-9b</code> (đối tượng chính) và <code>qwen/qwen3.5-27b</code> (đối chứng). Đầu ra của 27B <b>không được xem là đáp án chuẩn tuyệt đối</b>. Cả hai dùng chung prompt tổng quát dạng <i>zero-shot</i> có bổ sung ràng buộc liên thông đồ thị (mọi hoạt động và cổng khai báo đều phải nằm trên đường đi từ <code>START</code> tới <code>END</code>; cổng <code>split</code> có ≥ 2 luồng ra, <code>join</code> có ≥ 2 luồng vào).</p>

  <p>Trong bước kiểm thử dò đường ban đầu (3 văn bản) trên OpenRouter, nhóm phát hiện hai nguồn nhiễu hạ tầng: (1) <code>27B</code> mặc định bật suy luận nội bộ không giới hạn còn <code>9B</code> mặc định tắt; và (2) cờ ép <code>response_format: json_object</code> gây lỗi lặp chuỗi số trên một số máy chủ <code>27B</code>. Cả hai đã được xử lý triệt để trước khi chạy chính thức bằng cấu hình cố định giống hệt nhau: <code>temperature=0.2</code>, <code>top_p=0.9</code>, <code>repetition_penalty=1.05</code>, <code>seed=42</code>, <code>max_tokens=8192</code>, <code>reasoning.enabled=false</code>, và không ép grammar bên ngoài.</p>

  <h3>B. Cấu trúc JSON Trung gian (IR) và Tách biệt Dịch XML</h3>
  <p>Cả hai mô hình sinh <b>cấu trúc JSON trung gian (IR)</b> gồm 6 nhóm thành phần: <code>roles</code>, <code>activities</code>, <code>gateways</code> (<code>XOR</code>/<code>AND</code> kèm <code>split</code>/<code>join</code>), <code>loops</code>, <code>sequence_flows</code> và <code>end_events</code>. Mọi phần tử đều yêu cầu trường <code>evidence</code> trích nguyên văn từ tài liệu nguồn. Khung đánh giá <b>chấm trực tiếp trên JSON IR</b>; việc dịch xác định <code>JSON IR → BPMN 2.0 XML</code> (<code>src/ir_to_bpmn.py</code>) được tách thành mô-đun mã kiểm chứng độc lập bằng <i>unit test</i> (<code>tests/test_pipeline.py</code>) nhằm tách năng lực hiểu nghiệp vụ khỏi cú pháp XML.</p>

  <h3>C. Khung 5 Chiều, 8 Lỗi Nghiêm trọng và Chống Thiên lệch</h3>
  <p>Khung kết hợp 3 nguồn bằng chứng: (1) kiểm tra tự động bằng mã trên JSON IR (<code>Q1</code>, <code>Q2</code>, chỉ số cấu trúc <code>Q4</code>), (2) văn bản nguồn và chú giải chuẩn PET, và (3) <b>mô hình chấm điểm ẩn danh (LLM Judge)</b> <code>google/gemini-3.8-flash</code> (<code>reasoning.effort=medium</code>, <code>temperature=0.0</code>, <code>seed=42</code>, <code>max_tokens=24000</code>) chấm theo thang rubric 1–5 (<b>Bảng I</b>).</p>

  <div class="keep-together">
    <div class="tbl-cap">Bảng I. Năm chiều đánh giá chất lượng trực tiếp trên JSON IR</div>
    <table>
      <thead>
        <tr><th>Chiều</th><th>Cơ sở</th><th>Phạm vi đo lường</th></tr>
      </thead>
      <tbody>
        <tr><td><b>Q1 · Kỹ thuật</b></td><td>BEF4LLM</td><td>Hợp lệ JSON, đủ trường, toàn vẹn tham chiếu ID. <i>(Tiên quyết)</i></td></tr>
        <tr><td><b>Q2 · Cú pháp</b></td><td>SIQ, BEF4LLM</td><td>Dò đường tĩnh <code>START→END</code>, không nút cô lập/nhánh cụt. <i>(Tiên quyết)</i></td></tr>
        <tr><td><b>Q3 · Ngữ nghĩa</b></td><td>SEQUAL, BEF4LLM</td><td>5 tiêu chí <code>S1–S5</code> (hoạt động, không bịa, điều kiện, vai trò, trình tự). <b>(Chính)</b></td></tr>
        <tr><td><b>Q4 · Dễ đọc</b></td><td>SIQ, BEF4LLM</td><td>Độ rõ nhãn (1–5) + mật độ đồ thị, tỷ lệ <code>evidence</code>. <i>(Bổ sung)</i></td></tr>
        <tr><td><b>Q5 · Hành vi</b></td><td>Kourani, Soundness</td><td><b>Độ đúng hành vi theo văn bản</b>: tuần tự, XOR, AND, lặp, kết thúc. <b>(Chính)</b></td></tr>
      </tbody>
    </table>
  </div>

  <p>Khung phân loại 8 lỗi nghiêm trọng (<code>CE1–CE8</code>, chi tiết ở <b>Bảng V</b>) yêu cầu bắt buộc có vị trí IR và trích dẫn nguồn. Trường hợp văn bản gốc mơ hồ hoặc thiếu bằng chứng được gắn nhãn <b>chưa đủ căn cứ kết luận (<code>Uncertain</code>)</b> và báo cáo riêng. Nhãn thứ cấp <code>Good IR</code> đạt khi qua <code>Q1</code>, <code>Q2</code>, đạt <code>Q3 ≥ 4</code> (có kiểm tra độ nhạy mốc 3, 4, 5) và không mắc lỗi <code>CE1–CE8</code>.</p>

  <p>Như minh họa ở <b>Hình 1</b>, quy trình chống thiên lệch thực hiện <b>một lượt chấm 5 chiều duy nhất</b>: ẩn danh ngẫu nhiên thành <code>Mẫu A/B</code> (<code>seed=42</code>) → chấm độc lập từng mẫu → <b>cố định điểm</b> bằng tệp <code>locked_blind_scores.jsonl</code> kèm mã băm <code>SHA-256</code> → chỉ sau khi xác minh toàn vẹn <code>SHA-256</code> mới mở tên <code>9B</code> vs <code>27B</code> để khoanh vùng các điểm khác biệt cần xác minh lại theo văn bản nguồn và rubric, tuyệt đối không sửa điểm đã cố định.</p>

  <h2>IV. Thiết kế Thực nghiệm và Tái lập</h2>
  <p>Dữ liệu được tách bạch hai giai đoạn: <b>Pilot Study</b> trên trọn bộ <b>45 văn bản PET v1.1</b> [1] (tiếng Anh, có chú giải chuẩn thực thể và quan hệ luồng) và <b>Main Study</b> độc lập ở giai đoạn sau. Sáu đặc trưng độ phức tạp (<code>F1–F6</code>) được trích độc lập từ văn bản và chú giải chuẩn PET: độ dài <code>F1</code> (TB 151.4 từ), số hoạt động <code>F2</code> (TB 11.2), số cổng <code>F3</code> (TB 2.8; 36/45 có XOR, 8/45 có AND), số vai trò <code>F4</code> (TB 4.8; 44/45 đa vai trò), tín hiệu vòng lặp <code>F5</code> (13/45 văn bản), và số quan hệ luồng <code>F6</code> (TB 15.0).</p>

  <p>Phân tích thống kê dùng hệ số tương quan hạng <b>Spearman (ρ)</b>, khoảng tin cậy 95% (Bootstrap 500 lần) và kiểm tra đa cộng tuyến chéo giữa <code>F1–F6</code>.</p>

  <div class="repro-box">
    <b>Tái lập nhanh cho người đánh giá (Không cần API key):</b> Toàn bộ mã nguồn viết bằng thuần Python 3.9+ (không cần cài thư viện ngoài). Chạy duy nhất lệnh <code>python3 -m src.verify_reproducibility</code> để tự động kiểm tra: (1) 7/7 <i>unit test</i> (Q1/Q2 JSON IR, bộ dịch BPMN XML, Spearman), (2) checksum SHA-256 của 45 văn bản PET, (3) tính toàn vẹn SHA-256 của 90 bản điểm đã cố định, và (4) tái sinh toàn bộ bảng CSV/JSON/Markdown báo cáo.
  </div>

  <h2>V. Kết quả Thực nghiệm trên 45 Văn bản PET</h2>
  <p>Thực nghiệm hoàn tất 100% trên <b>45 văn bản PET v1.1</b> (90 lượt sinh JSON IR, 90 lượt chấm ẩn danh, 0 lỗi parse). Mã băm cố định điểm đã xác minh là <code>{sha_short}</code>. Tổng chi phí toàn thực nghiệm là <b>${m['total_cost']:.3f}</b>; trong đó chi phí sinh của <code>9B</code> (<b>${p9['cost']:.4f}</b>, độ trễ trung vị <b>{p9['median_lat']:.2f}s</b>) thấp hơn <b>10.6 lần</b> và nhanh hơn <b>10.3 lần</b> so với <code>27B</code> (<b>${p27['cost']:.4f}</b>, trung vị <b>{p27['median_lat']:.2f}s</b>).</p>

  <h3>A. Hồ sơ Năng lực 5 Chiều và Cấu trúc BPMN (RQ1.1)</h3>

  <!-- TABLE II: Full-width capability summary -->
  <div class="span-all">
    <div class="tbl-cap">Bảng II. Hồ sơ năng lực 5 chiều, độ nhạy ngưỡng Good IR, Uncertain và hiệu quả chi phí (N = 45 PET v1.1)</div>
    <table>
      <thead>
        <tr>
          <th>Mô hình</th>
          <th class="num">Q1 Kỹ thuật</th>
          <th class="num">Q2 Cú pháp</th>
          <th class="num">Q3 Ngữ nghĩa (S1–S5)</th>
          <th class="num">Q4 Dễ đọc</th>
          <th class="num">Q5 Hành vi</th>
          <th class="num">Good IR (≥3 / ≥4 / ≥5)</th>
          <th class="num">Uncertain</th>
          <th class="num">Chi phí · Trễ TV</th>
        </tr>
      </thead>
      <tbody>
        <tr>
          <td><b>Qwen3.5-9B</b> <span class="muted">(chính)</span></td>
          <td class="num">75.6% (34/45)</td>
          <td class="num">57.8% (26/45)</td>
          <td class="num"><b>{s9['q3_mean']:.2f}</b> <span class="ci">({s9['s1_mean']:.1f}/{s9['s2_mean']:.1f}/{s9['s3_mean']:.1f}/{s9['s4_mean']:.1f}/{s9['s5_mean']:.1f})</span></td>
          <td class="num">{s9['q4_clarity_mean']:.2f}</td>
          <td class="num"><b>{s9['q5_mean']:.2f}</b></td>
          <td class="num">33.3% / <b>33.3%</b> / 17.8%</td>
          <td class="num">11.1% (5/45)</td>
          <td class="num">${p9['cost']:.4f} · {p9['median_lat']:.2f}s</td>
        </tr>
        <tr>
          <td><b>Qwen3.5-27B</b> <span class="muted">(đối chứng)</span></td>
          <td class="num">100.0% (45/45)</td>
          <td class="num">84.4% (38/45)</td>
          <td class="num"><b>{s27['q3_mean']:.2f}</b> <span class="ci">({s27['s1_mean']:.1f}/{s27['s2_mean']:.1f}/{s27['s3_mean']:.1f}/{s27['s4_mean']:.1f}/{s27['s5_mean']:.1f})</span></td>
          <td class="num">{s27['q4_clarity_mean']:.2f}</td>
          <td class="num"><b>{s27['q5_mean']:.2f}</b></td>
          <td class="num">48.9% / <b>48.9%</b> / 31.1%</td>
          <td class="num">42.2% (19/45)</td>
          <td class="num">${p27['cost']:.4f} · {p27['median_lat']:.2f}s</td>
        </tr>
      </tbody>
    </table>
  </div>

  <p><b>Bảng II</b> và <b>Hình 2(a)</b> cho thấy sự phân hóa rất rõ trong năng lực của <code>Qwen3.5-9B</code>. Về mặt trích xuất thực thể, <code>9B</code> đạt kết quả gần sát <code>27B</code> ở độ đầy đủ hoạt động (<code>S1 = 4.18</code> vs <code>4.38</code>), hạn chế thêm sai (<code>S2 = 4.04</code> vs <code>4.51</code>), gán vai trò (<code>S4 = 4.00</code> vs <code>4.47</code>) và đa vai trò (<code>3.89</code> vs <code>4.35</code>). Tuy nhiên, khoảng cách mở rộng rõ ở phần suy luận luồng điều khiển: điều kiện rẽ nhánh (<code>S3 = 3.42</code>), thứ tự trình tự (<code>S5 = 3.18</code>), cấu trúc <code>XOR</code> (<code>2.79</code> vs <code>3.76</code>), vòng lặp (<code>2.57</code> vs <code>4.08</code>), và <b>yếu nhất là cấu trúc song song <code>AND</code> (<code>1.89</code> vs <code>3.80</code>, chênh lệch <code>-1.91</code> điểm)</b>. Tỷ lệ <code>Good IR</code> không đổi giữa mốc <code>≥3</code> và <code>≥4</code> vì hầu hết các mẫu đạt điểm 3 đều đã mắc lỗi nghiêm trọng <code>CE1–CE8</code>.</p>

  <!-- FIGURE 2: Dual Panel SVG (Constructs + F3 Threshold) -->
  <div class="span-all">
    <div class="fig-frame">
      {_construct_and_threshold_svg(m)}
    </div>
    <div class="fig-cap"><b>Hình 2.</b> (a) So sánh điểm trung bình của 9B và 27B theo 5 cấu trúc BPMN; (b) Tỷ lệ đạt <i>Good IR</i> (≥4, không lỗi CE) theo 3 tầng số cổng <code>F3</code> trên N = 45 văn bản PET.</div>
  </div>

  <h3>B. Ngưỡng Độ phức tạp của 9B và 27B (RQ1.2)</h3>
  <p><b>Bảng III</b> trình bày tương quan hạng Spearman giữa 6 đặc trưng đầu vào với <code>Q3</code> và <code>Q5</code>. Số cổng điều khiển (<code>F3</code>: <code>ρ = -0.690</code> ở Q3, <code>-0.688</code> ở Q5) và số quan hệ luồng (<code>F6</code>: <code>-0.675</code> / <code>-0.687</code>) gắn chặt nhất với sự suy giảm của <code>9B</code>, kế đến là độ dài văn bản (<code>F1</code>) và số hoạt động (<code>F2</code>). Ngược lại, số vai trò (<code>F4</code>) chỉ tương quan yếu (<code>-0.152</code> ở Q3), khẳng định <code>9B</code> vững trước quy trình nhiều vai trò nhưng dễ vỡ khi cấu trúc điều khiển dày. Kiểm tra đa cộng tuyến cho thấy <code>F1–F2</code> (<code>ρ = 0.93</code>), <code>F1–F6</code> (<code>0.89</code>) và <code>F3–F6</code> (<code>0.87</code>) đi cùng nhau mạnh, nên cần diễn giải như tổ hợp độ phức tạp cấu trúc.</p>

  <!-- TABLE III: Spearman 9B & 27B -->
  <div class="span-all">
    <div class="tbl-cap">Bảng III. Tương quan Spearman (<span style="text-transform:none;">ρ</span> và 95% Bootstrap CI) giữa F1–F6 với Q3 và Q5 của 9B và 27B (N = 45)</div>
    <table>
      <thead>
        <tr>
          <th>Đặc trưng độ phức tạp đầu vào</th>
          <th class="num">9B · Q3 (ρ, 95% CI)</th>
          <th class="num">9B · Q5 (ρ, 95% CI)</th>
          <th class="num">27B · Q3 (ρ, 95% CI)</th>
          <th class="num">27B · Q5 (ρ, 95% CI)</th>
        </tr>
      </thead>
      <tbody>{"".join(sp_rows)}</tbody>
    </table>
  </div>

  <p>Khi phân tầng trực tiếp 45 văn bản theo <code>F3</code>, <code>F1</code> và <code>F2</code> (<b>Bảng IV</b> và <b>Hình 2(b)</b>), ba vùng ngưỡng vận hành hiện lên rất sắc nét cho quyết định triển khai nội bộ:</p>
  <ol>
    <li><b>Vùng 1 — 9B đáp ứng ngang hoặc nhỉnh hơn 27B</b> (<code>F3 ≤ 1</code> cổng hoặc <code>F1 ≤ 80</code> từ hoặc <code>F2 ≤ 6</code> hoạt động): 9B đạt <b>73%–77% Good IR</b> (<code>Q3 = 4.08–4.18</code>, <code>Q5 = 4.23–4.38</code>), ngang bằng thậm chí cao hơn 27B ở nhóm <code>F3 ≤ 1</code> (75% vs 69%) và <code>F1 ≤ 80</code> từ (77% vs 62%) với chi phí rẻ hơn ~10 lần.</li>
    <li><b>Vùng 2 — Phân hóa mạnh, 27B vượt trội</b> (<code>2–3</code> cổng hoặc <code>81–160</code> từ): 9B tụt về <b>20%–23% Good IR</b>, trong khi 27B giữ mức <b>40%–59%</b> (<code>Q5 ≈ 3.7–4.1</code>). Đây là vùng chuyển lên mô hình lớn mang lại hiệu quả rõ nhất.</li>
    <li><b>Vùng 3 — Cả hai mô hình đều cần kiểm tra thủ công</b> (<code>F3 ≥ 4</code> cổng hoặc <code>F1 &gt; 160</code> từ): 9B đạt <b>0% Good IR</b> (<code>0/14</code> và <code>0/10</code>), còn 27B cũng giảm xuống <b>10%–36%</b> — cho thấy các quy trình dài, dày cổng cần con người rà soát hoặc chia nhỏ văn bản.</li>
  </ol>

  <!-- TABLE IV: Threshold Stratification -->
  <div class="span-all">
    <div class="tbl-cap">Bảng IV. Phân tầng ngưỡng vận hành thực tế giữa Qwen3.5-9B và Qwen3.5-27B theo F3, F1, F2 (N = 45)</div>
    <table>
      <thead>
        <tr>
          <th>Trục</th>
          <th>Phân tầng độ phức tạp</th>
          <th class="num">N</th>
          <th class="num">9B · Q3 / Q5</th>
          <th class="num">9B · Good IR</th>
          <th class="num">27B · Q3 / Q5</th>
          <th class="num">27B · Good IR</th>
        </tr>
      </thead>
      <tbody>{thresh_rows}</tbody>
    </table>
  </div>

  <h3>C. Phân bố Lỗi Nghiêm trọng và Ca Thực tế (RQ1.3)</h3>
  <p><b>Bảng V</b> và <b>Hình 3</b> tổng hợp 8 nhóm lỗi nghiêm trọng trên 45 văn bản. Tổng lượt lỗi giảm <b>54%</b> khi chuyển từ <code>9B</code> (70 lượt) sang <code>27B</code> (32 lượt). Bốn lỗi chi phối 73% tổng lỗi của <code>9B</code> gồm <code>CE3</code> (sai XOR: 19 lượt), <code>CE4</code> (sai song song AND: 13 lượt), <code>CE1</code> (thiếu bước: 10 lượt) và <code>CE6</code> (sai vòng lặp: 9 lượt). Khi nâng lên <code>27B</code>, các lỗi mang tính hành vi cấu trúc như vòng lặp (<code>CE6</code>: -89%), kết thúc quy trình (<code>CE7</code>: -88%) và song song (<code>CE4</code>: -62%) giảm mạnh nhất, trong khi lỗi rẽ nhánh <code>CE3</code> (12 lượt) vẫn dai dẳng trên văn bản nhiều điều kiện.</p>

  <!-- TABLE V + FIGURE 3 -->
  <div class="span-all">
    <div class="tbl-cap">Bảng V. Phân bố 8 nhóm lỗi nghiêm trọng CE1–CE8 (Số lượt và số văn bản bị ảnh hưởng / 45)</div>
    <table>
      <thead>
        <tr>
          <th>Mã</th>
          <th>Loại lỗi nghiêm trọng</th>
          <th>Chiều liên quan</th>
          <th class="num">9B · Lượt (VB)</th>
          <th class="num">27B · Lượt (VB)</th>
          <th class="num">Giảm</th>
        </tr>
      </thead>
      <tbody>{"".join(ce_rows)}</tbody>
    </table>
    <div class="fig-frame" style="margin-top:6px;">
      {_errors_svg(m)}
    </div>
    <div class="fig-cap"><b>Hình 3.</b> So sánh tần suất 8 nhóm lỗi nghiêm trọng <code>CE1–CE8</code> giữa Qwen3.5-9B và Qwen3.5-27B trên 45 văn bản PET.</div>
  </div>

  <p>Đối chiếu 2×2 sau khi mở tên ghi nhận: <b>{mx['both']}/45</b> (28.9%) cả hai cùng đạt <code>Good IR</code>; <b>{mx['only_27']}/45</b> (20.0%) chỉ <code>27B</code> đạt; <b>{mx['only_9']}/45</b> (4.4%) <b>chỉ <code>9B</code> đạt</b> (<code>doc-10.7</code>, <code>doc-10.8</code>); và <b>{mx['neither']}/45</b> (46.7%) cả hai chưa đạt. Có <b>{m['flagged']}/45</b> văn bản được gắn cờ khoanh vùng khác biệt kèm phiếu kiểm tra chéo thủ công (12 quy trình phân tầng tại <code>manual_spot_check_worksheet.md</code>).</p>

  <div class="case-box">
    <b>Bốn ca thực tế tiêu biểu (trích trực tiếp từ dữ liệu PET đã cố định điểm):</b><br>
    • <b><code>doc-10.1</code> (29 từ, 4 HĐ, 1 cổng):</b> Quy trình ngắn, cả 9B và 27B đều đạt <code>Q1=Đ, Q2=Đ, Q3=5, Q5=5</code>, không lỗi.<br>
    • <b><code>doc-1.1</code> (159 từ, 11 HĐ, 5 cổng — sản xuất xe đạp):</b> 9B nhầm cổng <code>XOR</code> thành <code>AND</code> (<code>CE3</code>) và thiếu <code>AND-join</code> đồng bộ trước lắp ráp (<code>CE4</code>) → <code>Q3=2, Q5=2</code>; còn 27B đạt <code>Q3=4, Q5=5</code>, không lỗi.<br>
    • <b><code>doc-10.8</code> (77 từ, 8 HĐ, 1 cổng):</b> <b>9B đạt trọn <code>Q3=5, Q5=5</code></b>, còn 27B bỏ cô lập nhánh <code>A3</code> (<code>Q2=L, CE3, Q5=2</code>) — minh chứng thực tế vì sao không được xem 27B là đáp án chuẩn tuyệt đối [5].<br>
    • <b><code>doc-1.4</code> (220 từ, 11 HĐ, 1 cổng — quy trình IPO):</b> 27B vượt qua cả <code>Q1</code> và <code>Q2</code> nhưng vẫn xếp sai thứ tự nghiệp vụ (<code>CE2, Q3=2, Q5=2</code>) — đúng hình mẫu <i>hợp lệ kỹ thuật nhưng sai hành vi</i>.
  </div>

  <h2>VI. Giả định, Giới hạn và Hướng Phát triển</h2>
  <h3>A. Giả định Thiết kế</h3>
  <ul>
    <li><b>A1 (Cấu hình gốc của SLM):</b> Đánh giá <code>Qwen3.5-9B</code> ở thiết lập prompt tổng quát, một lượt sinh, không <i>fine-tune</i> và không vòng lặp tự sửa để đo năng lực nguyên bản.</li>
    <li><b>A2 (Vai trò đối chứng cùng họ):</b> Dùng <code>Qwen3.5-27B</code> để kiểm soát biến nhiễu kiến trúc và hỗ trợ khoanh vùng khác biệt sau khi cố định điểm, không mặc định 27B luôn đúng.</li>
    <li><b>A3 (Tách lớp JSON IR và XML):</b> Chấm trực tiếp chất lượng trên JSON IR, còn bộ dịch BPMN 2.0 XML được bảo chứng bằng <i>unit test</i> độc lập.</li>
  </ul>

  <h3>B. Giới hạn đã Nhận diện</h3>
  <p>Kết quả trong báo cáo mang tính quan sát thực nghiệm trên cấu hình cụ thể, không khẳng định quan hệ nhân quả hay suy rộng mặc định cho mọi SLM. Bốn giới hạn chính gồm: (1) số liệu hiện tại thuộc giai đoạn <i>Pilot Study</i> trên 45 văn bản PET tiếng Anh; (2) điểm <code>Q3–Q5</code> do <code>Gemini 3.8 Flash</code> chấm ẩn danh, chưa hoàn tất đối chứng từ chuyên gia BPMN và chưa chạy lặp đo độ ổn định nội bộ của Judge; (3) kiểm tra <code>Q2</code> mới là dò đường đồ thị tĩnh, chưa chạy bộ kiểm chứng hình thức <i>Workflow Soundness</i> đầy đủ [6]; và (4) các biến <code>F1, F2, F3, F6</code> có đa cộng tuyến cao (0.61–0.93).</p>

  <h3>C. Hướng Phát triển (Future Work)</h3>
  <ol>
    <li><b>Mở rộng Tập chính độc lập (Main Study):</b> Kiểm chứng lại 3 vùng ngưỡng trên tập dữ liệu độc lập với PET (từ benchmark Kourani et al. [2] và tài liệu quy trình tiếng Việt nội bộ).</li>
    <li><b>Thẩm định chuyên gia &amp; đo ổn định Judge:</b> Hoàn tất phiếu kiểm tra chéo thủ công (tính Cohen's κ) và chạy cờ <code>--stability-check</code> đã cài sẵn để hiệu chuẩn sai lệch của mô hình chấm điểm.</li>
    <li><b>Kiểm chứng hình thức &amp; mở rộng họ SLM:</b> Tích hợp kiểm tra <i>Soundness</i> cho BPMN XML sinh ra từ JSON IR và mở rộng thực nghiệm sang các họ SLM khác (Llama, Gemma, Phi).</li>
    <li><b>Thiết kế quy tắc chọn mô hình nội bộ:</b> Dùng ngưỡng <code>F3 / F1</code> đã xác lập để chọn tự động giữa 9B (quy trình ít cổng), 27B (trung bình) và rà soát thủ công (quy trình dài, nhiều cổng).</li>
  </ol>

  <h2>VII. Kết luận</h2>
  <p>Báo cáo đã xây dựng và kiểm chứng thành công một <b>khung đánh giá toàn diện cho mô hình ngôn ngữ nhỏ trong Text-to-BPMN</b> nhằm giải bài toán cân bằng chất lượng và chi phí khi triển khai nội bộ. Nhờ kết hợp cấu trúc JSON trung gian có dẫn chứng, tách biệt bộ dịch BPMN XML bằng <i>unit test</i>, đánh giá 5 chiều trọng tâm ngữ nghĩa – hành vi và quy trình 3 bước <b>ẩn danh → cố định điểm SHA-256 → khoanh vùng khác biệt</b>, thực nghiệm trên trọn bộ 45 văn bản PET v1.1 đã trả lời rõ câu hỏi nghiên cứu: <code>Qwen3.5-9B</code> đáp ứng tốt và tiết kiệm hơn 10 lần trên các quy trình ngắn, ít cổng (<code>F3 ≤ 1</code> hoặc <code>F1 ≤ 80</code> từ), nhưng suy giảm mạnh khi nhiều cổng rẽ nhánh hoặc có cấu trúc song song <code>AND</code>. Bộ mã nguồn mở kèm lệnh kiểm tra ngoại tuyến giúp khung dễ dàng tái lập và mở rộng cho các nghiên cứu tiếp theo.</p>

  <h2>Tài liệu Tham khảo</h2>
  <div class="refs">
    <p>[1] P. Bellan, H. van der Aa, M. Dragoni, C. Ghidini, and S. P. Ponzetto, “PET: An Annotated Dataset for Process Extraction from Natural Language Text,” <i>arXiv:2203.04860</i>, 2022.</p>
    <p>[2] H. Kourani, A. Berti, D. Schuster, and W. M. P. van der Aalst, “Evaluating large language models on business process modeling: framework, benchmark, and self-improvement analysis,” <i>Software and Systems Modeling</i>, 2025. doi:10.1007/s10270-025-01318-w.</p>
    <p>[3] L. F. Hörner, M. Möller, and M. Reichert, “Automatically Generating BPMN 2.0 Process Models from Natural Language Process Descriptions: Challenges, Framework, Quality Assessment,” <i>Business &amp; Information Systems Engineering</i>, vol. 68, no. 1, pp. 59–83, 2026. doi:10.1007/s12599-025-00983-x.</p>
    <p>[4] G. Soliman, N. A. Wars, and H. Hesham, “Size matters less: how fine-tuned small LLMs excel in BPMN generation,” <i>Journal of Electrical Systems and Information Technology</i>, 2025. doi:10.1186/s43067-025-00288-9.</p>
    <p>[5] C. Lauer, P. Pfeiffer, A. Rombach, and N. Mehdiyev, “Assessing the Business Process Modeling Competences of Large Language Models,” <i>Information Systems</i>, vol. 142, 102761, 2026 (arXiv:2601.21787).</p>
    <p>[6] W. M. P. van der Aalst et al., “Soundness of Workflow Nets: Classification, Decidability, and Analysis,” <i>Formal Aspects of Computing</i>, vol. 23, pp. 333–363, 2011. doi:10.1007/s00165-010-0161-4.</p>
    <p>[7] J. Krogstie, <i>Quality in Business Process Modeling</i>. Springer, 2016.</p>
    <p>[8] L. Chen, M. Zaharia, and J. Zou, “FrugalGPT: How to Use Large Language Models While Reducing Cost and Improving Performance,” <i>TMLR</i>, 2024.</p>
    <p>[9] I. Ong et al., “RouteLLM: Learning to Route LLMs from Preference Data,” <i>ICLR</i>, 2025.</p>
    <p>[10] L. Zheng et al., “Judging LLM-as-a-Judge with MT-Bench and Chatbot Arena,” <i>NeurIPS</i>, 2023.</p>
  </div>

</div>
</body>
</html>
"""


def _render_pdf(html_str: str, pdf_path: Path) -> Path:
    pdf_path.parent.mkdir(parents=True, exist_ok=True)
    html_path = pdf_path.with_suffix(".html")
    html_path.write_text(html_str, encoding="utf-8")
    cmd = [
        CHROME_BIN,
        "--headless=new",
        "--disable-gpu",
        "--no-pdf-header-footer",
        f"--print-to-pdf={pdf_path}",
        html_path.as_uri(),
    ]
    res = subprocess.run(cmd, capture_output=True, text=True, check=False)
    if res.returncode != 0 or not pdf_path.exists():
        raise RuntimeError(f"Chrome PDF export failed for {pdf_path.name} (code {res.returncode}): {res.stderr}")
    print(f"Exported PDF -> {pdf_path} ({pdf_path.stat().st_size} bytes)")
    return pdf_path


def main() -> None:
    parser = argparse.ArgumentParser(description="Build 1-page A4 Cover Insert PDF and IEEE Two-Column Paper PDF.")
    parser.add_argument("--dataset", default="pilot_pet", choices=["pilot_pet", "main_study"])
    parser.add_argument("--out-dir", type=Path, default=PROJECT_ROOT / "publications")
    args = parser.parse_args()

    metrics = _load_metrics(args.dataset)
    _render_pdf(build_cover_insert_html(metrics), args.out_dir / "Trang_long_Gioi_thieu_A4.pdf")
    _render_pdf(build_ieee_paper_html(metrics), args.out_dir / "Bao_cao_IEEE_Text2BPMN.pdf")


if __name__ == "__main__":
    main()
