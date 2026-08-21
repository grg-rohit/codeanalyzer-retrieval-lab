"""OpenRouterProvider — hosted LLM via OpenRouter's OpenAI-compatible API.

Falls back to OllamaProvider on any HTTP 4xx/5xx error.
The API key is never logged.

Security: source-code content must be redacted before reaching this class.
"""

from __future__ import annotations

import json
from collections.abc import AsyncIterator
from typing import Any

import httpx
import structlog

from codeanalyzer.providers.llm import LLMProvider, LLMResponse, Message

logger = structlog.get_logger(__name__)

_CHAT_PATH = "/chat/completions"


class OpenRouterProvider(LLMProvider):
    """LLMProvider backed by OpenRouter's chat completions endpoint."""

    name = "openrouter"

    def __init__(
        self,
        api_key: str = "",
        base_url: str = "",
        model: str = "",
        fallback: LLMProvider | None = None,
    ) -> None:
        from codeanalyzer.config import get_settings

        s = get_settings()
        self._api_key = api_key or s.openrouter_api_key
        self._base_url = (base_url or s.openrouter_base_url).rstrip("/")
        self._model = model or s.openrouter_model
        self._fallback = fallback

    def _headers(self) -> dict[str, str]:
        return {
            "Authorization": f"Bearer {self._api_key}",
            "Content-Type": "application/json",
            "HTTP-Referer": "https://codeanalyzer.local",
            "X-Title": "CodeAnalyzer",
        }

    async def complete(
        self,
        prompt: str,
        *,
        model: str | None = None,
        max_tokens: int = 2048,
        temperature: float = 0.2,
        stop: list[str] | None = None,
    ) -> LLMResponse:
        messages = [Message(role="user", content=prompt)]
        return await self.chat(messages, model=model, max_tokens=max_tokens, temperature=temperature)

    async def chat(
        self,
        messages: list[Message],
        *,
        model: str | None = None,
        max_tokens: int = 2048,
        temperature: float = 0.2,
    ) -> LLMResponse:
        if not self._api_key:
            if self._fallback:
                return await self._fallback.chat(messages, model=model,
                                                  max_tokens=max_tokens, temperature=temperature)
            raise RuntimeError("OPENROUTER_API_KEY is not set and no fallback configured")

        payload: dict[str, Any] = {
            "model": model or self._model,
            "messages": [m.to_dict() for m in messages],
            "max_tokens": max_tokens,
            "temperature": temperature,
        }
        try:
            async with httpx.AsyncClient(timeout=120.0) as client:
                resp = await client.post(
                    f"{self._base_url}{_CHAT_PATH}",
                    json=payload,
                    headers=self._headers(),
                )
                resp.raise_for_status()
            data = resp.json()
            content = data["choices"][0]["message"]["content"]
            usage = data.get("usage", {})
            logger.info(
                "openrouter_chat_complete",
                model=data.get("model"),
                prompt_tokens=usage.get("prompt_tokens"),
                completion_tokens=usage.get("completion_tokens"),
            )
            return LLMResponse(
                content=content,
                model=data.get("model", self._model),
                usage={
                    "prompt_tokens": usage.get("prompt_tokens", 0),
                    "completion_tokens": usage.get("completion_tokens", 0),
                },
                raw=data,
            )
        except Exception as exc:
            logger.warning("openrouter_chat_failed", error=type(exc).__name__)
            if self._fallback:
                logger.info("falling back to local LLM")
                return await self._fallback.chat(messages, model=None,
                                                  max_tokens=max_tokens, temperature=temperature)
            raise

    async def stream(
        self,
        messages: list[Message],
        *,
        model: str | None = None,
        max_tokens: int = 2048,
        temperature: float = 0.2,
    ) -> AsyncIterator[str]:
        if not self._api_key:
            if self._fallback:
                async for chunk in self._fallback.stream(
                    messages, model=model, max_tokens=max_tokens, temperature=temperature
                ):
                    yield chunk
                return
            raise RuntimeError("OPENROUTER_API_KEY is not set and no fallback configured")

        payload: dict[str, Any] = {
            "model": model or self._model,
            "messages": [m.to_dict() for m in messages],
            "max_tokens": max_tokens,
            "temperature": temperature,
            "stream": True,
        }
        try:
            async with httpx.AsyncClient(timeout=300.0) as client, client.stream(
                "POST",
                f"{self._base_url}{_CHAT_PATH}",
                json=payload,
                headers=self._headers(),
            ) as resp:
                    resp.raise_for_status()
                    async for line in resp.aiter_lines():
                        line = line.strip()
                        if not line or line == "data: [DONE]":
                            continue
                        raw = line[6:] if line.startswith("data: ") else line
                        try:
                            chunk = json.loads(raw)
                            delta = chunk["choices"][0].get("delta", {}).get("content", "")
                            if delta:
                                yield delta
                        except (json.JSONDecodeError, KeyError):
                            continue
        except Exception as exc:
            logger.warning("openrouter_stream_failed", error=type(exc).__name__)
            if self._fallback:
                async for chunk in self._fallback.stream(
                    messages, model=None, max_tokens=max_tokens, temperature=temperature
                ):
                    yield chunk
            else:
                raise

    async def is_available(self) -> bool:
        return bool(self._api_key)
