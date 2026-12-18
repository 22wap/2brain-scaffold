"""OpenAI-compatible chat completions that must answer with one JSON object."""
from __future__ import annotations

import json
import os
import re
import time
import urllib.error
import urllib.request

from config import BrainError, Config

FENCE_RE = re.compile(r"```(?:json)?\s*(\{.*\})\s*```", re.S)
RETRY_HINT = "Ce n'était pas un objet JSON valide. Réponds uniquement par l'objet JSON demandé."


def extract_json(text: str) -> dict:
    """The JSON object of a model reply: bare, fenced, or surrounded by prose."""
    candidates = [text.strip()]
    fenced = FENCE_RE.search(text)
    if fenced:
        candidates.append(fenced.group(1))
    start, end = text.find("{"), text.rfind("}")
    if 0 <= start < end:
        candidates.append(text[start:end + 1])
    for candidate in candidates:
        try:
            value = json.loads(candidate)
        except json.JSONDecodeError:
            continue
        if isinstance(value, dict):
            return value
    raise ValueError("pas d'objet JSON dans la réponse")


def _content(data: dict) -> str:
    content = ((data.get("choices") or [{}])[0].get("message") or {}).get("content") or ""
    if isinstance(content, list):  # some servers return typed parts
        content = "".join(part.get("text", "") for part in content if isinstance(part, dict))
    return content


def chat_json(cfg: Config, prompt: str, max_tokens: int | None = None, attempts: int = 3) -> tuple[dict, dict]:
    """Send `prompt` as a single user message; returns (parsed JSON, token usage)."""
    url = cfg.llm.base_url.rstrip("/") + "/chat/completions"
    headers = {"Content-Type": "application/json"}
    key = os.environ.get(cfg.llm.api_key_env, "") if cfg.llm.api_key_env else ""
    if key:
        headers["Authorization"] = f"Bearer {key}"
    messages = [{"role": "user", "content": prompt}]
    usage = {"prompt_tokens": 0, "completion_tokens": 0}
    for attempt in range(1, attempts + 1):
        body = json.dumps({"model": cfg.llm.model, "messages": messages,
                           "max_tokens": max_tokens or cfg.llm.max_tokens}).encode("utf-8")
        request = urllib.request.Request(url, data=body, headers=headers)
        try:
            with urllib.request.urlopen(request, timeout=600) as response:
                data = json.load(response)
        except urllib.error.HTTPError as e:
            retryable = e.code in (408, 429) or e.code >= 500
            if not retryable or attempt == attempts:
                raise BrainError(f"LLM : HTTP {e.code} {e.read().decode('utf-8', 'replace')[:300]}") from e
            time.sleep(20 * attempt)
            continue
        except (urllib.error.URLError, TimeoutError) as e:
            if attempt == attempts:
                raise BrainError(f"LLM injoignable ({url}) : {e}") from e
            time.sleep(20 * attempt)
            continue
        for k in usage:
            usage[k] += int((data.get("usage") or {}).get(k) or 0)
        text = _content(data)
        try:
            return extract_json(text), usage
        except ValueError:
            if attempt == attempts:
                raise BrainError(f"LLM : réponse sans objet JSON : {text[:300]}") from None
            messages += [{"role": "assistant", "content": text}, {"role": "user", "content": RETRY_HINT}]
    raise BrainError("LLM : aucune réponse exploitable")
