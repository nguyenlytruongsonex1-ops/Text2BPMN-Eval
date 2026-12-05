from __future__ import annotations

import hashlib
import json
import os
from pathlib import Path
from typing import Any, Dict

PROJECT_ROOT = Path(__file__).resolve().parent.parent


def load_dotenv(env_path: Path | None = None) -> None:
    """Load simple KEY=VALUE lines from .env into os.environ without overwriting existing vars."""
    path = env_path or (PROJECT_ROOT / ".env")
    if not path.exists():
        return
    for raw_line in path.read_text(encoding="utf-8").splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, val = line.split("=", 1)
        key = key.strip()
        val = val.strip().strip('"').strip("'")
        if key and key not in os.environ:
            os.environ[key] = val


def load_experiment_config(config_path: Path | None = None) -> Dict[str, Any]:
    path = config_path or (PROJECT_ROOT / "configs" / "experiment_config.json")
    return json.loads(path.read_text(encoding="utf-8"))


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


def sha256_text(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def build_registry_snapshot(config: Dict[str, Any]) -> Dict[str, Any]:
    """Capture cryptographic hashes of protocol files for reviewer reproducibility."""
    gen_prompt = PROJECT_ROOT / config["generation"]["prompt_file"]
    ir_schema = PROJECT_ROOT / config["generation"]["ir_schema_file"]
    judge_prompt = PROJECT_ROOT / config["blind_judge"]["prompt_file"]
    cfg_file = PROJECT_ROOT / "configs" / "experiment_config.json"

    return {
        "experiment_name": config["experiment_name"],
        "protocol_version": config["protocol_version"],
        "config_sha256": sha256_file(cfg_file),
        "ir_generation_prompt_sha256": sha256_file(gen_prompt),
        "ir_schema_sha256": sha256_file(ir_schema),
        "judge_prompt_sha256": sha256_file(judge_prompt),
        "generation_models": config["generation"]["models"],
        "generation_params": config["generation"]["params"],
        "judge_model": config["blind_judge"]["model_id"],
        "judge_params": config["blind_judge"]["params"],
    }
