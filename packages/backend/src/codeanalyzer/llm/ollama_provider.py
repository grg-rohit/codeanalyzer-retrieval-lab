"""OllamaProvider — local LLM via Ollama's HTTP API.

Connects to the Ollama container at OLLAMA_BASE_URL.
Model name is configurable via OLLAMA_MODEL (default: llama3.2).

Security: source-code content is never logged, only token counts.
"""

from __future__ import annotations

import json
from collections.abc import AsyncIterator
from typing import Any

import httpx
import structlog

from codeanalyzer.providers.llm import LLMProvider, LLMResponse, Message

logger = structlog.get_logger(__name__)

_CHAT_PATH = "/api/chat"
_GENERATE_PATH = "/api/generate"
_TAGS_PATH = "/api/tags"


class OllamaProvider(LLMProvider):
    """LLMProvider backed by a local Ollama instance."""

    name = "ollama"

    def __init__(self, base_url: str = "", model: str = "") -> None:
        from codeanalyzer.config import get_settings

        s = get_settings()
        self._base_url = (base_url or s.ollama_base_url).rstrip("/")
        self._model = model or s.ollama_model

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
        return await self.chat(
            messages, model=model, max_tokens=max_tokens, temperature=temperature
        )

    async def chat(
        self,
        messages: list[Message],
        *,
        model: str | None = None,
        max_tokens: int = 2048,
        temperature: float = 0.2,
    ) -> LLMResponse:
        payload = {
            "model": model or self._model,
            "messages": [m.to_dict() for m in messages],
            "stream": False,
            "options": {
                "temperature": temperature,
                "num_predict": max_tokens,
            },
        }
        async with httpx.AsyncClient(timeout=120.0) as client:
            resp = await client.post(f"{self._base_url}{_CHAT_PATH}", json=payload)
            resp.raise_for_status()
        data = resp.json()
        content = data.get("message", {}).get("content", "")
        usage = {
            "prompt_tokens": data.get("prompt_eval_count", 0),
            "completion_tokens": data.get("eval_count", 0),
        }
        logger.info(
            "ollama_chat_complete",
            model=data.get("model"),
            prompt_tokens=usage["prompt_tokens"],
            completion_tokens=usage["completion_tokens"],
            # Never log content
        )
        return LLMResponse(content=content, model=data.get("model", self._model), usage=usage, raw=data)

    async def stream(
        self,
        messages: list[Message],
        *,
        model: str | None = None,
        max_tokens: int = 2048,
        temperature: float = 0.2,
    ) -> AsyncIterator[str]:
        payload = {
            "model": model or self._model,
            "messages": [m.to_dict() for m in messages],
            "stream": True,
            "options": {
                "temperature": temperature,
                "num_predict": max_tokens,
            },
        }
        async with httpx.AsyncClient(timeout=300.0) as client, client.stream(
            "POST", f"{self._base_url}{_CHAT_PATH}", json=payload
        ) as resp:
                resp.raise_for_status()
                async for line in resp.aiter_lines():
                    if not line.strip():
                        continue
                    try:
                        chunk: dict[str, Any] = json.loads(line)
                    except json.JSONDecodeError:
                        continue
                    delta = chunk.get("message", {}).get("content", "")
                    if delta:
                        yield delta
                    if chunk.get("done"):
                        break

    async def is_available(self) -> bool:
        try:
            async with httpx.AsyncClient(timeout=5.0) as client:
                resp = await client.get(f"{self._base_url}{_TAGS_PATH}")
            return resp.status_code == 200
        except Exception:
            return False
