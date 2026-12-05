from __future__ import annotations

import json
import os
import time
import urllib.error
import urllib.request
from typing import Any, Dict, List, Optional

from src.config_loader import load_dotenv


class OpenRouterClient:
    """Minimal, zero-dependency OpenRouter Chat Completions client with full audit logging."""

    def __init__(
        self,
        api_key: Optional[str] = None,
        base_url: Optional[str] = None,
        timeout_sec: int = 180,
        max_retries: int = 4,
    ) -> None:
        load_dotenv()
        self.api_key = api_key or os.environ.get("OPENROUTER_API_KEY", "").strip()
        if not self.api_key:
            raise RuntimeError(
                "OPENROUTER_API_KEY is not set. Copy .env.example to .env and configure your key."
            )
        self.base_url = (
            base_url
            or os.environ.get("OPENROUTER_BASE_URL", "https://openrouter.ai/api/v1")
        ).rstrip("/")
        self.timeout_sec = timeout_sec
        self.max_retries = max_retries

    def chat_completion(
        self,
        model: str,
        messages: List[Dict[str, str]],
        params: Optional[Dict[str, Any]] = None,
    ) -> Dict[str, Any]:
        payload: Dict[str, Any] = {
            "model": model,
            "messages": messages,
        }
        if params:
            for k, v in params.items():
                if k in {"num_runs"}:
                    continue
                payload[k] = v

        url = f"{self.base_url}/chat/completions"
        body = json.dumps(payload).encode("utf-8")
        headers = {
            "Authorization": f"Bearer {self.api_key}",
            "Content-Type": "application/json",
            "HTTP-Referer": "https://github.com/text2bpmn-eval",
            "X-Title": "Text2BPMN-SLM-Evaluation-Framework",
        }

        last_err: Optional[Exception] = None
        for attempt in range(1, self.max_retries + 1):
            t0 = time.monotonic()
            req = urllib.request.Request(url, data=body, headers=headers, method="POST")
            try:
                with urllib.request.urlopen(req, timeout=self.timeout_sec) as resp:
                    raw_bytes = resp.read()
                    latency_ms = round((time.monotonic() - t0) * 1000, 1)
                    parsed = json.loads(raw_bytes.decode("utf-8"))
                    choice = (parsed.get("choices") or [{}])[0]
                    msg = choice.get("message") or {}
                    return {
                        "ok": True,
                        "requested_model": model,
                        "served_model": parsed.get("model"),
                        "provider_id": parsed.get("id"),
                        "latency_ms": latency_ms,
                        "finish_reason": choice.get("finish_reason"),
                        "content": msg.get("content") or "",
                        "reasoning": msg.get("reasoning") or msg.get("reasoning_content"),
                        "usage": parsed.get("usage") or {},
                        "raw_response": parsed,
                    }
            except urllib.error.HTTPError as e:
                err_body = e.read().decode("utf-8", errors="replace")
                last_err = RuntimeError(f"HTTP {e.code}: {err_body}")
                if e.code in {429, 500, 502, 503, 504} and attempt < self.max_retries:
                    time.sleep(min(2 ** attempt, 20))
                    continue
                break
            except urllib.error.URLError as e:
                last_err = e
                # Do not sleep/retry on immediate DNS resolution errors
                if "nodename nor servname" in str(e) or "Name or service not known" in str(e):
                    break
                if attempt < self.max_retries:
                    time.sleep(min(2 ** attempt, 20))
                    continue
                break
            except Exception as e:
                last_err = e
                if attempt < self.max_retries:
                    time.sleep(min(2 ** attempt, 20))
                    continue
                break

        return {
            "ok": False,
            "requested_model": model,
            "error": str(last_err),
            "content": "",
            "reasoning": None,
            "usage": {},
        }
