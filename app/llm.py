"""Gemini client (REST) with JSON output, one retry on bad JSON, usage logging, and a mock mode.

Key comes from the GEMINI_API_KEY environment variable (free AI Studio key). It is never written to disk.
Set GTM_MOCK=1 to run the whole pipeline offline with canned, clearly-labelled outputs.
"""
from __future__ import annotations

import json
import os
import re
import threading
import time
from typing import Any

import httpx

API_BASE = "https://generativelanguage.googleapis.com/v1beta"


class LLMError(RuntimeError):
    pass


class LLMUserError(LLMError):
    """An LLMError whose message is safe and useful to show to the user."""


class UsageLedger:
    """FR-J1: in-memory usage ledger (tokens and calls per stage)."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self.entries: list[dict[str, Any]] = []

    def add(self, stage: str, model: str, usage: dict[str, Any], latency_ms: int, ok: bool) -> None:
        with self._lock:
            self.entries.append({
                "ts": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
                "stage": stage,
                "model": model,
                "prompt_tokens": usage.get("promptTokenCount", 0),
                "output_tokens": usage.get("candidatesTokenCount", 0),
                "total_tokens": usage.get("totalTokenCount", 0),
                "latency_ms": latency_ms,
                "ok": ok,
            })

    def summary(self) -> dict[str, Any]:
        with self._lock:
            return {
                "calls": len(self.entries),
                "total_tokens": sum(e["total_tokens"] for e in self.entries),
                "entries": list(self.entries[-50:]),
            }


ledger = UsageLedger()


def is_mock() -> bool:
    mode = os.environ.get("GTM_MOCK", "").lower()
    if not mode and os.getenv("DJANGO_SETTINGS_MODULE"):
        return not bool(os.getenv("GEMINI_API_KEY"))
    return mode in {"1", "true", "yes"}


TIMEOUT = float(os.environ.get("GEMINI_TIMEOUT", "60"))


def model_name() -> str:
    return os.environ.get("GEMINI_MODEL", "gemini-3.5-flash-lite")


def _extract_json(text: str) -> Any:
    text = text.strip()
    fence = re.search(r"```(?:json)?\s*(.*?)```", text, re.S)
    if fence:
        text = fence.group(1).strip()
    try:
        return json.loads(text)
    except json.JSONDecodeError:
        # last resort: first {...} or [...] block
        m = re.search(r"(\{.*\}|\[.*\])", text, re.S)
        if m:
            return json.loads(m.group(1))
        raise


def _call(stage: str, prompt: str, system: str, json_mode: bool, grounded: bool,
          images: list[dict] | None = None) -> tuple[str, dict]:
    key = os.environ.get("GEMINI_API_KEY")
    if not key:
        raise LLMError("GEMINI_API_KEY is not set. Export it, or run with GTM_MOCK=1 for offline demo output.")
    body: dict[str, Any] = {
        "systemInstruction": {"parts": [{"text": system}]},
        "contents": [{"role": "user", "parts": [{"text": prompt}] + [
            {"inline_data": {"mime_type": im["mime"], "data": im["b64"]}} for im in (images or [])]}],
        "generationConfig": {"temperature": 0.4, "thinkingConfig": {"thinkingLevel": "low"}},
    }
    if grounded:
        # Google Search grounding; JSON mime type is not combined with tools, so JSON is parsed from text.
        body["tools"] = [{"google_search": {}}]
    elif json_mode:
        body["generationConfig"]["responseMimeType"] = "application/json"
    model = model_name()
    t0 = time.monotonic()

    def post():
        return httpx.post(
            f"{API_BASE}/models/{model}:generateContent",
            headers={"x-goog-api-key": key, "content-type": "application/json"},
            json=body,
            timeout=httpx.Timeout(TIMEOUT, connect=10),
        )
    try:
        r = post()
        if r.status_code == 400 and "thinking" in r.text.lower():
            # Older models reject thinkingLevel; retry with their default.
            body["generationConfig"].pop("thinkingConfig", None)
            r = post()
    except httpx.TimeoutException as e:
        ledger.add(stage, model, {}, int((time.monotonic() - t0) * 1000), False)
        raise LLMUserError(f"Gemini did not answer within {TIMEOUT:.0f} seconds. Try again.") from e
    except httpx.HTTPError as e:
        ledger.add(stage, model, {}, int((time.monotonic() - t0) * 1000), False)
        raise LLMError(f"Gemini request failed: {e}") from e
    latency = int((time.monotonic() - t0) * 1000)
    if r.status_code != 200:
        ledger.add(stage, model, {}, latency, False)
        if r.status_code == 429:
            raise LLMUserError("Gemini rate limit or quota reached (HTTP 429). Wait a minute or use a paid API key.")
        if r.status_code == 404:
            raise LLMUserError(f"Gemini model '{model}' not found (HTTP 404). Fix GEMINI_MODEL.")
        if r.status_code in (401, 403):
            raise LLMUserError(f"Gemini rejected the API key (HTTP {r.status_code}). Check GEMINI_API_KEY.")
        raise LLMError(f"Gemini returned HTTP {r.status_code}: {r.text[:400]}")
    data = r.json()
    ledger.add(stage, model, data.get("usageMetadata", {}), latency, True)
    try:
        cand = data["candidates"][0]
        text = "".join(p.get("text", "") for p in cand["content"]["parts"])
    except (KeyError, IndexError) as e:
        raise LLMError(f"Gemini returned no content: {json.dumps(data)[:400]}") from e
    return text, cand.get("groundingMetadata", {})


# Last prompt per stage, kept so tests and the debug endpoint can show exactly what the model was sent.
last_prompts: dict[str, dict[str, Any]] = {}


def generate_json(stage: str, prompt: str, system: str, grounded: bool = False,
                  images: list[dict] | None = None) -> tuple[Any, dict]:
    """Return (parsed_json, grounding_metadata). One retry on invalid JSON (NFR-2).

    images: list of {"mime", "b64", "label"} sent as inline image parts (multimodal) for image-only slides.
    """
    if not os.getenv("DJANGO_SETTINGS_MODULE"):
        last_prompts[stage] = {"prompt": prompt, "images": [im.get("label", "") for im in images or []]}
    if is_mock():
        from . import mock
        return mock.respond(stage, prompt), {}
    last_err: Exception | None = None
    for attempt in range(2):
        p = prompt if attempt == 0 else prompt + "\n\nYour previous answer was not valid JSON. Return ONLY valid JSON."
        text, grounding = _call(stage, p, system, json_mode=True, grounded=grounded, images=images)
        try:
            return _extract_json(text), grounding
        except (json.JSONDecodeError, ValueError) as e:
            last_err = e
    raise LLMError(f"{stage}: model output was not valid JSON after retry ({last_err})")
