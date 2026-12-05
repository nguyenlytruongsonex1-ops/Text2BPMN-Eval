from __future__ import annotations

import json
import sys
import unittest
from pathlib import Path

from src.analyze_results import analyze_dataset
from src.config_loader import PROJECT_ROOT, sha256_file
from src.run_blind_judge import verify_lock_integrity


def main() -> int:
    print("=== Text2BPMN Reproducibility & Integrity Check (Offline — No API Key Needed) ===\n")

    # 1. Run unit tests (Q1/Q2 IR validator + deterministic IR->BPMN XML translator + Spearman)
    print("[1/4] Running unit tests (tests/test_pipeline.py)...")
    suite = unittest.defaultTestLoader.discover(str(PROJECT_ROOT / "tests"))
    result = unittest.TextTestRunner(verbosity=1).run(suite)
    if not result.wasSuccessful():
        print("FAIL: Unit tests failed.")
        return 1

    # 2. Verify PET v1.1 dataset checksum
    print("\n[2/4] Verifying PET v1.1 dataset SHA-256 checksum...")
    manifest_path = PROJECT_ROOT / "data" / "pilot_pet" / "manifest.json"
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    ds_path = PROJECT_ROOT / manifest["processed_file"]
    actual_ds_sha = sha256_file(ds_path)
    if actual_ds_sha != manifest["processed_sha256"]:
        print(f"FAIL: Dataset SHA-256 mismatch! Expected {manifest['processed_sha256']}, got {actual_ds_sha}")
        return 1
    print(f"  OK: {manifest['num_documents']} PET documents verified (SHA-256: {actual_ds_sha[:16]}...)")

    # 3. Verify SHA-256 lock of blind scores (cố định điểm)
    print("\n[3/4] Verifying SHA-256 lock on blind evaluation scores (cố định điểm)...")
    locked = verify_lock_integrity("pilot_pet")
    sha_meta = json.loads(
        (PROJECT_ROOT / "results" / "pilot_pet" / "blind_eval" / "locked_blind_scores.sha256").read_text(encoding="utf-8")
    )
    print(f"  OK: {len(locked)} locked blind records verified (SHA-256: {sha_meta['sha256'][:16]}...)")

    # 4. Re-derive RQ1.1–RQ1.3 reports deterministically from locked scores
    print("\n[4/4] Re-computing RQ1.1–RQ1.3 tables directly from locked blind scores...")
    md_path = analyze_dataset("pilot_pet")
    summary = json.loads(
        (PROJECT_ROOT / "results" / "pilot_pet" / "reports" / "rq1_summary.json").read_text(encoding="utf-8")
    )
    s9 = summary["rq1_1_capability"]["qwen3.5-9b"]
    s27 = summary["rq1_1_capability"]["qwen3.5-27b"]
    print(
        f"  OK: Re-derived N={s9['n_processes']} docs | "
        f"9B (Q3={s9['q3_mean']}, Q5={s9['q5_mean']}, GoodIR={s9['good_ir_sensitivity']['threshold_4']['rate']*100:.1f}%) | "
        f"27B (Q3={s27['q3_mean']}, Q5={s27['q5_mean']}, GoodIR={s27['good_ir_sensitivity']['threshold_4']['rate']*100:.1f}%)"
    )
    print(f"  Report ready at: {md_path.relative_to(PROJECT_ROOT)}")
    print("\nALL CHECKS PASSED. Reproducibility verified.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
