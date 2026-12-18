"""LLM access through the OpenAI-compatible chat API (Groq, Ollama, OpenAI, Gemini and others).

Configuration comes only from the environment. API keys are never logged and never appear in error text.
"""
from __future__ import annotations

import logging
import time
from dataclasses import dataclass
from typing import Protocol
from urllib.parse import urlparse

import httpx

from app.core.config import settings

logger = logging.getLogger(__name__)


class LLMError(RuntimeError):
    """Generation failed. The message is safe to show to a user."""


class LLMNotConfigured(LLMError):
    """A provider is selected but required settings (such as the API key) are missing."""


@dataclass(frozen=True)
class LLMResult:
    text: str
    model: str
    latency_ms: int
    prompt_tokens: int | None = None
    completion_tokens: int | None = None


class LLMProvider(Protocol):
    name: str
    model: str

    async def complete(self, system: str, user: str) -> LLMResult: ...


def _is_local(url: str) -> bool:
    """A model server that needs no API key: loopback, a Docker service name (no dot, e.g. ``ollama``), or the
    Docker host alias. Anything with a public-looking domain name is treated as a hosted API that needs a key."""
    host = (urlparse(url).hostname or "").lower()
    return host in {"localhost", "127.0.0.1", "::1", "host.docker.internal"} or ("." not in host and bool(host))


class OpenAICompatibleProvider:
    name = "openai_compatible"

    def __init__(self, base_url: str, model: str, api_key: str | None, timeout: float, max_tokens: int):
        self.base_url = base_url.rstrip("/")
        self.model = model
        self._api_key = api_key
        self.timeout = timeout
        self.max_tokens = max_tokens

    async def complete(self, system: str, user: str) -> LLMResult:
        headers = {"Content-Type": "application/json"}
        if self._api_key:
            headers["Authorization"] = f"Bearer {self._api_key}"
        payload = {
            "model": self.model,
            "messages": [{"role": "system", "content": system}, {"role": "user", "content": user}],
            "temperature": 0.1,
            "max_tokens": self.max_tokens,
        }
        started = time.perf_counter()
        try:
            async with httpx.AsyncClient(timeout=self.timeout) as client:
                resp = await client.post(f"{self.base_url}/chat/completions", headers=headers, json=payload)
        except httpx.TimeoutException as exc:
            raise LLMError("The language model did not respond in time.") from exc
        except httpx.HTTPError as exc:
            raise LLMError("The language model could not be reached.") from exc

        if resp.status_code in (401, 403):
            raise LLMError("The language-model provider rejected the credentials.")
        if resp.status_code == 429:
            raise LLMError("The language-model provider is rate limiting requests. Try again shortly.")
        if resp.status_code >= 400:
            logger.warning("LLM provider returned HTTP %s", resp.status_code)      # status only, never the body
            raise LLMError(f"The language-model provider returned an error (HTTP {resp.status_code}).")
        try:
            body = resp.json()
            text = body["choices"][0]["message"]["content"] or ""
            usage = body.get("usage") or {}
        except (ValueError, KeyError, IndexError, TypeError) as exc:
            raise LLMError("The language-model provider returned an unexpected response.") from exc
        return LLMResult(
            text=text.strip(), model=str(body.get("model") or self.model),
            latency_ms=int((time.perf_counter() - started) * 1000),
            prompt_tokens=usage.get("prompt_tokens"), completion_tokens=usage.get("completion_tokens"),
        )


_override: LLMProvider | None = None


def set_provider(provider: LLMProvider | None) -> None:
    """Replace the provider (tests)."""
    global _override
    _override = provider


def get_provider() -> LLMProvider | None:
    """The configured provider, or None when generation is switched off (retrieval-only mode)."""
    if _override is not None:
        return _override
    kind = (settings.LLM_PROVIDER or "none").strip().lower()
    if kind in ("", "none"):
        return None
    if kind != "openai_compatible":
        raise LLMNotConfigured(f"Unknown LLM_PROVIDER '{settings.LLM_PROVIDER}'. Use 'none' or 'openai_compatible'.")
    if not settings.LLM_API_KEY and not _is_local(settings.LLM_BASE_URL):
        raise LLMNotConfigured("LLM_API_KEY is not set. Add it to backend/.env (it is never stored in the code).")
    return OpenAICompatibleProvider(
        settings.LLM_BASE_URL, settings.LLM_MODEL, settings.LLM_API_KEY,
        settings.LLM_TIMEOUT_SECONDS, settings.LLM_MAX_TOKENS,
    )


_probe_cache: dict[tuple[str, str], tuple[float, dict]] = {}


async def probe_provider(provider: "OpenAICompatibleProvider", ttl: float = 20.0) -> dict:
    """Is the configured model server reachable and does it have the model? Cheap, cached for a few seconds.

    Returns {"reachable": bool, "model_available": bool | None, "problem": str | None}. Never raises, never
    includes credentials.
    """
    key = (provider.base_url, provider.model)
    now = time.monotonic()
    cached = _probe_cache.get(key)
    if cached and now - cached[0] < ttl:
        return cached[1]
    headers = {"Authorization": f"Bearer {provider._api_key}"} if provider._api_key else {}
    result: dict
    try:
        async with httpx.AsyncClient(timeout=3.0) as client:
            resp = await client.get(f"{provider.base_url}/models", headers=headers)
        if resp.status_code in (401, 403):
            result = {"reachable": True, "model_available": None, "problem": "The model server rejected the credentials."}
        elif resp.status_code >= 400:
            # some hosted APIs do not list models; reaching the server is all we can say
            result = {"reachable": True, "model_available": None, "problem": None}
        else:
            ids = {str(m.get("id", "")) for m in (resp.json().get("data") or [])}
            have = provider.model in ids or any(i.split(":")[0] == provider.model.split(":")[0] and ":" not in provider.model for i in ids)
            result = {"reachable": True, "model_available": have if ids else None,
                      "problem": None if have or not ids else f"The model server is running but model '{provider.model}' is not downloaded yet."}
    except (httpx.HTTPError, ValueError):
        result = {"reachable": False, "model_available": None, "problem": "The model server could not be reached."}
    _probe_cache[key] = (now, result)
    return result
