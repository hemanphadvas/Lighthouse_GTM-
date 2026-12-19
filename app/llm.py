"""Gemini client (REST) with JSON output, one retry on bad JSON, usage logging, and a mock mode.

Key comes from the GEMINI_API_KEY environment variable (free AI Studio key). It is never written to disk.
Set GTM_MOCK=1 to run the whole pipeline offline with canned, clearly-labelled outputs.
"""
from __future__ import annotations

import json
import logging
import os
import re
import threading
import time
from typing import Any

import httpx

OPENAI_BASE = "https://api.openai.com/v1"
GROK_BASE = "https://api.x.ai/v1"
GROQ_BASE = "https://api.groq.com/openai/v1"
OPENROUTER_BASE = "https://openrouter.ai/api/v1"
API_BASE = "https://generativelanguage.googleapis.com/v1beta"
log = logging.getLogger(__name__)

PROVIDER_DEFAULTS = {
    "gemini": ("GEMINI", "gemini-3.5-flash-lite"),
    "openai": ("OPENAI", "gpt-4o-mini"),
    "groq": ("GROQ", "openai/gpt-oss-20b"),
    "grok": ("XAI", "grok-4.7"),
    "openrouter": ("OPENROUTER", "openrouter/free"),
}
MODEL_FALLBACKS = {
    "openrouter": ["openrouter/free", "openai/gpt-oss-20b"],
    "groq": ["openai/gpt-oss-20b", "openai/gpt-oss-120b"],
}


class LLMError(RuntimeError):
    pass


class LLMUserError(LLMError):
    """An LLMError whose message is safe and useful to show to the user."""


class _ProviderFailure(LLMError):
    def __init__(self, provider_name: str, model: str, detail: str):
        self.provider_name = provider_name
        self.model = model
        self.detail = detail
        super().__init__(f"{provider_name} ({model}) failed: {detail}")


class UsageLedger:
    """FR-J1: in-memory usage ledger (tokens and calls per stage)."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self.entries: list[dict[str, Any]] = []

    def add(self, stage: str, model: str, usage: dict[str, Any], latency_ms: int,
            ok: bool, provider_name: str = "") -> None:
        with self._lock:
            self.entries.append({
                "ts": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
                "stage": stage,
                "provider": provider_name,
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


log = logging.getLogger(__name__)
ledger = UsageLedger()


def _env_values(*names: str) -> list[str]:
    values: list[str] = []
    for name in names:
        values.extend(part.strip() for part in re.split(r"[,\n\r]+", os.getenv(name, "")) if part.strip())
    return list(dict.fromkeys(values))


def provider_keys(name: str) -> list[str]:
    prefix = PROVIDER_DEFAULTS[name][0]
    aliases = ("GROK",) if name == "grok" else ()
    names = [f"{prefix}_API_KEY", f"{prefix}_API_KEYS"] + [
        f"{alias}_API_KEY" for alias in aliases
    ] + [f"{alias}_API_KEYS" for alias in aliases]
    keys = _env_values(*names) + [
        os.getenv(f"{prefix}_API_KEY_{index}", "").strip()
        for index in range(2, 11) if os.getenv(f"{prefix}_API_KEY_{index}", "").strip()
    ]
    for alias in aliases:
        keys += [os.getenv(f"{alias}_API_KEY_{index}", "").strip()
                 for index in range(2, 11) if os.getenv(f"{alias}_API_KEY_{index}", "").strip()]
    return list(dict.fromkeys(keys))


def configured_providers() -> list[str]:
    supported = tuple(PROVIDER_DEFAULTS)
    requested = [p.lower() for p in _env_values("LLM_PROVIDER_ORDER") if p.lower() in supported]
    primary = os.getenv("LLM_PROVIDER", "").strip().lower()
    if primary in supported:
        requested.insert(0, primary)
    if not requested:
        requested = ["gemini", "groq", "openrouter", "openai", "grok"]
    ordered = list(dict.fromkeys(requested + list(supported)))
    return [p for p in ordered if provider_keys(p)]


def provider_models(name: str) -> list[str]:
    prefix, default = PROVIDER_DEFAULTS[name]
    names = [f"{prefix}_MODEL", f"{prefix}_MODELS"]
    if name == "grok":
        names.extend(("GROK_MODEL", "GROK_MODELS"))
    models = _env_values(*names)
    return list(dict.fromkeys(models + MODEL_FALLBACKS.get(name, [default])))


def provider() -> str:
    """Return the first configured provider in the failover order."""
    chosen = os.environ.get("LLM_PROVIDER", "").strip().lower()
    providers = configured_providers()
    if chosen in providers:
        return chosen
    return providers[0] if providers else "gemini"


def groq_key() -> str | None:
    return os.getenv("GROQ_API_KEY") or os.getenv("Groq_API") or os.getenv("GROQ_API")


def api_key() -> str | None:
    return next((key for name in configured_providers() for key in provider_keys(name)), None)


def is_mock() -> bool:
    mode = os.environ.get("GTM_MOCK", "").lower()
    if not mode and os.getenv("DJANGO_SETTINGS_MODULE"):
        return not bool(api_key())
    return mode in {"1", "true", "yes"}


TIMEOUT = float(os.environ.get("LLM_TIMEOUT") or os.environ.get("GEMINI_TIMEOUT", "60"))


# Groq retires models often; on a 404 the app picks the first of these the key can use.
GROQ_PREFERRED = ["openai/gpt-oss-120b", "openai/gpt-oss-20b", "qwen/qwen3.8-27b",
                  "llama-3.3-70b-versatile", "llama-3.1-8b-instant"]
_groq_fallback: str | None = None


def _pick_groq_model(key: str, failed: str) -> str | None:
    global _groq_fallback
    try:
        r = httpx.get("https://api.groq.com/openai/v1/models",
                      headers={"authorization": f"Bearer {key}"}, timeout=10)
        ids = [m["id"] for m in r.json().get("data", []) if m.get("active", True)]
    except (httpx.HTTPError, ValueError, KeyError, TypeError):
        return None
    usable = [i for i in ids if i != failed and not any(
        t in i for t in ("whisper", "guard", "tts", "orpheus", "safeguard", "distil"))]
    choice = next((m for m in GROQ_PREFERRED if m in usable), usable[0] if usable else None)
    if choice:
        _groq_fallback = choice
    return choice


def model_name() -> str:
    return provider_models(provider())[0]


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


def _call_compatible(provider_name: str, base_url: str, stage: str, prompt: str,
                     system: str, json_mode: bool, model: str, key: str,
                     grounded: bool = False,
                     images: list[dict] | None = None) -> tuple[str, dict]:
    content: list[dict[str, Any]] = [{"type": "text", "text": prompt}] + [
        {"type": "image_url", "image_url": {"url": f"data:{im['mime']};base64,{im['b64']}"}}
        for im in (images or [])]
    body: dict[str, Any] = {
        "model": model,
        "temperature": 0.4,
        "messages": [
            {"role": "system", "content": system + ("\nRespond with valid JSON only." if json_mode else "")},
            {"role": "user", "content": content},
        ],
    }
    if json_mode and not grounded:
        body["response_format"] = {"type": "json_object"}
    if grounded and provider_name == "openrouter":
        body["tools"] = [{"type": "openrouter:web_search"}]
    t0 = time.monotonic()

    def post():
        return httpx.post(f"{base}/chat/completions",
                          headers={"authorization": f"Bearer {key}", "content-type": "application/json"},
                          json=body, timeout=httpx.Timeout(TIMEOUT, connect=10))
    try:
        r = httpx.post(f"{base_url}/chat/completions",
                       headers={"authorization": f"Bearer {key}", "content-type": "application/json"},
                       json=body, timeout=httpx.Timeout(TIMEOUT, connect=10))
    except httpx.HTTPError as e:
        ledger.add(stage, model, {}, int((time.monotonic() - t0) * 1000), False, provider_name)
        reason = f"timed out after {TIMEOUT:.0f}s" if isinstance(e, httpx.TimeoutException) else "network/request error"
        raise _ProviderFailure(provider_name, model, reason) from e
    latency = int((time.monotonic() - t0) * 1000)
    if r.status_code != 200:
        ledger.add(stage, model, {}, latency, False, provider_name)
        raise _ProviderFailure(provider_name, model, f"HTTP {r.status_code}")
    try:
        data = r.json()
    except ValueError as e:
        ledger.add(stage, model, {}, latency, False, provider_name)
        raise _ProviderFailure(provider_name, model, "invalid JSON response") from e
    try:
        content = data["choices"][0]["message"]["content"]
    except (KeyError, IndexError) as e:
        ledger.add(stage, model, {}, latency, False, provider_name)
        raise _ProviderFailure(provider_name, model, "response contained no content") from e
    if not content:
        ledger.add(stage, model, {}, latency, False, provider_name)
        raise _ProviderFailure(provider_name, model, "response contained no content")
    usage = data.get("usage", {})
    ledger.add(stage, model, {"promptTokenCount": usage.get("prompt_tokens", 0),
                              "candidatesTokenCount": usage.get("completion_tokens", 0)}, latency, True, provider_name)
    return content, {}


def _call(stage: str, prompt: str, system: str, json_mode: bool, grounded: bool,
          images: list[dict] | None = None) -> tuple[str, dict]:
    provider_order = configured_providers()
    if grounded:
        # OpenRouter provides compatible server-side web search for a fallback provider.
        provider_order = [name for name in provider_order if name in {"gemini", "openrouter"}]
        if not provider_order:
            raise LLMUserError("Grounded competitor research requires a configured Gemini or OpenRouter API key.")
    failures: list[str] = []
    openai_compatible = {
        "openai": OPENAI_BASE,
        "groq": GROQ_BASE,
        "grok": GROK_BASE,
        "openrouter": OPENROUTER_BASE,
    }
    for provider_name in provider_order:
        for model in provider_models(provider_name):
            for key in provider_keys(provider_name):
                try:
                    if provider_name == "gemini":
                        result = _call_gemini(stage, prompt, system, json_mode, grounded,
                                              model, key, images)
                    else:
                        result = _call_compatible(provider_name, openai_compatible[provider_name], stage,
                                                  prompt, system, json_mode, model, key, grounded, images)
                    if json_mode:
                        try:
                            _extract_json(result[0])
                        except (json.JSONDecodeError, ValueError):
                            raise _ProviderFailure(provider_name, model, "response was not valid JSON")
                    return result
                except _ProviderFailure as exc:
                    failures.append(str(exc))
                    log.warning("LLM provider attempt failed; continuing failover chain: %s", exc)
    if failures:
        raise LLMUserError("All configured LLM providers failed. " + " | ".join(failures[-12:]))
    if not grounded:
        raise LLMUserError("All configured LLM providers failed: no API keys are configured.")
    raise LLMUserError("All configured LLM providers failed: no Gemini or OpenRouter key is configured for grounded research.")


def _call_gemini(stage: str, prompt: str, system: str, json_mode: bool, grounded: bool,
                 model: str, key: str, images: list[dict] | None = None) -> tuple[str, dict]:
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
    except httpx.HTTPError as e:
        ledger.add(stage, model, {}, int((time.monotonic() - t0) * 1000), False, "gemini")
        reason = f"timed out after {TIMEOUT:.0f}s" if isinstance(e, httpx.TimeoutException) else "network/request error"
        raise _ProviderFailure("Gemini", model, reason) from e
    latency = int((time.monotonic() - t0) * 1000)
    if r.status_code != 200:
        ledger.add(stage, model, {}, latency, False, "gemini")
        raise _ProviderFailure("Gemini", model, f"HTTP {r.status_code}")
    try:
        data = r.json()
    except ValueError as e:
        ledger.add(stage, model, {}, latency, False, "gemini")
        raise _ProviderFailure("Gemini", model, "invalid JSON response") from e
    try:
        cand = data["candidates"][0]
        text = "".join(p.get("text", "") for p in cand["content"]["parts"])
    except (KeyError, IndexError) as e:
        ledger.add(stage, model, {}, latency, False, "gemini")
        raise _ProviderFailure("Gemini", model, "response contained no content") from e
    if not text:
        ledger.add(stage, model, {}, latency, False, "gemini")
        raise _ProviderFailure("Gemini", model, "response contained no content")
    ledger.add(stage, model, data.get("usageMetadata", {}), latency, True, "gemini")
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
