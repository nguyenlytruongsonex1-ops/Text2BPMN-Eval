from __future__ import annotations

import argparse
import json
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Tuple

from src.config_loader import PROJECT_ROOT, build_registry_snapshot, load_experiment_config
from src.ir_validator import evaluate_code_dimensions
from src.openrouter_client import OpenRouterClient


def load_jsonl(path: Path) -> List[Dict[str, Any]]:
    records: List[Dict[str, Any]] = []
    with path.open("r", encoding="utf-8") as f:
        for line in f:
            line = line.strip()
            if line:
                records.append(json.loads(line))
    return records


def _generate_one(
    client: OpenRouterClient,
    dataset_key: str,
    model_alias: str,
    model_id: str,
    doc: Dict[str, Any],
    run_idx: int,
    prompt_template: str,
    gen_params: Dict[str, Any],
    out_file: Path,
) -> Tuple[str, str, int, bool, bool, bool, Any]:
    pid = doc["process_id"]
    prompt = (
        prompt_template.replace("{{PROCESS_ID}}", pid)
        .replace("{{PROCESS_TEXT}}", doc["text"])
    )
    call_params = dict(gen_params)
    if run_idx > 1 and "seed" in call_params:
        call_params["seed"] = int(call_params["seed"]) + (run_idx - 1)

    resp = client.chat_completion(
        model=model_id,
        messages=[{"role": "user", "content": prompt}],
        params=call_params,
    )
    code_eval = evaluate_code_dimensions(resp.get("content", ""))

    record = {
        "process_id": pid,
        "dataset": dataset_key,
        "model_alias": model_alias,
        "model_id": model_id,
        "run_index": run_idx,
        "timestamp_utc": datetime.now(timezone.utc).isoformat(),
        "decoding_params": call_params,
        "api_ok": resp.get("ok", False),
        "api_error": resp.get("error"),
        "served_model": resp.get("served_model"),
        "provider_id": resp.get("provider_id"),
        "latency_ms": resp.get("latency_ms"),
        "finish_reason": resp.get("finish_reason"),
        "usage": resp.get("usage"),
        "raw_content": resp.get("content", ""),
        "raw_reasoning": resp.get("reasoning"),
        "parsed_ir": code_eval["parsed_ir"],
        "q1_validity": code_eval["q1_validity"],
        "q2_syntactic": code_eval["q2_syntactic"],
        "q4_pragmatic_proxies": code_eval["q4_pragmatic_proxies"],
    }
    out_file.write_text(json.dumps(record, ensure_ascii=False, indent=2), encoding="utf-8")
    return (
        model_alias,
        pid,
        run_idx,
        bool(record["api_ok"]),
        bool(record["q1_validity"]["passed"]),
        bool(record["q2_syntactic"]["passed"]),
        record["latency_ms"],
    )


def run_generation(
    dataset_key: str = "pilot_pet",
    limit: int | None = None,
    resume: bool = True,
    models_filter: List[str] | None = None,
    workers: int = 4,
) -> None:
    config = load_experiment_config()
    ds_path = PROJECT_ROOT / config["datasets"][dataset_key]["processed_file"]
    if not ds_path.exists():
        raise FileNotFoundError(f"Dataset file not found: {ds_path}. Run src/prepare_pet.py first.")

    docs = load_jsonl(ds_path)
    if limit is not None:
        docs = docs[:limit]

    prompt_template = (PROJECT_ROOT / config["generation"]["prompt_file"]).read_text(encoding="utf-8")
    gen_params = dict(config["generation"]["params"])
    num_runs = int(gen_params.get("num_runs", 1))
    models_cfg = config["generation"]["models"]

    out_root = PROJECT_ROOT / "results" / dataset_key / "generations"
    out_root.mkdir(parents=True, exist_ok=True)

    # Save immutable Model Registry snapshot
    registry_path = PROJECT_ROOT / "results" / dataset_key / "model_registry_snapshot.json"
    registry = build_registry_snapshot(config)
    registry["recorded_at_utc"] = datetime.now(timezone.utc).isoformat()
    registry["dataset_key"] = dataset_key
    registry["num_documents_scheduled"] = len(docs)
    registry_path.write_text(json.dumps(registry, ensure_ascii=False, indent=2), encoding="utf-8")

    client = OpenRouterClient()
    selected_models = [m for m in models_cfg.keys() if not models_filter or m in models_filter]
    jobs: List[Tuple[str, str, Dict[str, Any], int, Path]] = []

    for model_alias in selected_models:
        model_id = models_cfg[model_alias]["model_id"]
        model_dir = out_root / model_alias
        model_dir.mkdir(parents=True, exist_ok=True)
        for doc in docs:
            pid = doc["process_id"]
            safe_pid = pid.replace("/", "_").replace(" ", "_")
            for run_idx in range(1, num_runs + 1):
                out_file = model_dir / f"{safe_pid}_run{run_idx}.json"
                if resume and out_file.exists():
                    prev = json.loads(out_file.read_text(encoding="utf-8"))
                    if prev.get("api_ok"):
                        continue
                jobs.append((model_alias, model_id, doc, run_idx, out_file))

    print(
        f"Running generation on dataset='{dataset_key}' ({len(docs)} docs), "
        f"models={selected_models}, pending_jobs={len(jobs)}, workers={workers}",
        flush=True,
    )
    if not jobs:
        print("All scheduled generations already exist with api_ok=True.", flush=True)
        return

    done = 0
    with ThreadPoolExecutor(max_workers=max(1, workers)) as pool:
        futures = [
            pool.submit(
                _generate_one,
                client,
                dataset_key,
                m_alias,
                m_id,
                doc,
                r_idx,
                prompt_template,
                gen_params,
                out_f,
            )
            for (m_alias, m_id, doc, r_idx, out_f) in jobs
        ]
        for fut in as_completed(futures):
            done += 1
            m_alias, pid, r_idx, api_ok, q1, q2, lat = fut.result()
            print(
                f"  [{done}/{len(jobs)}] {m_alias} | {pid} run{r_idx} -> "
                f"api_ok={api_ok} | Q1={q1} | Q2={q2} | latency={lat}ms",
                flush=True,
            )


def main() -> None:
    parser = argparse.ArgumentParser(description="Generate JSON IRs independently for Qwen3.5-9B and Qwen3.5-27B.")
    parser.add_argument("--dataset", default="pilot_pet", choices=["pilot_pet", "main_study"])
    parser.add_argument("--limit", type=int, default=None, help="Limit number of documents (for smoke tests).")
    parser.add_argument("--no-resume", action="store_true", help="Overwrite existing generation files.")
    parser.add_argument("--models", nargs="*", default=None, help="Optional subset of model aliases.")
    parser.add_argument("--workers", type=int, default=4, help="Concurrent API workers (default: 4).")
    args = parser.parse_args()
    run_generation(
        dataset_key=args.dataset,
        limit=args.limit,
        resume=not args.no_resume,
        models_filter=args.models,
        workers=args.workers,
    )


if __name__ == "__main__":
    main()
