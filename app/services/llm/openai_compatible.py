from __future__ import annotations

import asyncio
import logging
import uuid

import httpx

from app.core.config import Settings
from app.services.llm.base import LLMError, LLMRequest

logger = logging.getLogger(__name__)


class OpenAICompatibleLLM:
    """Client for any OpenAI-compatible /chat/completions endpoint.

    Works with OpenCode Go, OpenAI, Ollama (/v1), LM Studio, OpenRouter and
    other compatible gateways.
    """

    def __init__(self, settings: Settings) -> None:
        self.settings = settings
        self.base_url = settings.llm_base_url.rstrip("/")
        self.model = settings.llm_model
        self.session_id = uuid.uuid4().hex

    async def generate(self, request: LLMRequest) -> str:
        url = f"{self.base_url}/chat/completions"
        headers = {
            "Content-Type": "application/json",
            "x-opencode-session": self.session_id,
        }
        if self.settings.llm_api_key:
            headers["Authorization"] = f"Bearer {self.settings.llm_api_key}"

        payload = {
            "model": self.model,
            "messages": [
                {"role": "system", "content": request.system},
                {"role": "user", "content": request.user},
            ],
            "temperature": self.settings.llm_temperature,
            "max_tokens": self.settings.llm_max_tokens,
            "stream": False,
        }

        last_error: Exception | None = None
        for attempt in range(1, self.settings.llm_max_attempts + 1):
            try:
                async with httpx.AsyncClient(timeout=self.settings.llm_timeout) as client:
                    response = await client.post(url, headers=headers, json=payload)
                if response.status_code in {429, 500, 502, 503, 504} and attempt < self.settings.llm_max_attempts:
                    logger.warning("LLM returned %s, retrying (%s/%s)", response.status_code, attempt, self.settings.llm_max_attempts)
                    await asyncio.sleep(2 ** (attempt - 1))
                    continue
                response.raise_for_status()
                data = response.json()
                choice = (data.get("choices") or [{}])[0]
                message = choice.get("message") or {}
                content = message.get("content")
                if not isinstance(content, str) or not content.strip():
                    usage = data.get("usage") or {}
                    reasoning = message.get("reasoning_content") or ""
                    reasoning_tokens = (usage.get("completion_tokens_details") or {}).get(
                        "reasoning_tokens"
                    )
                    raise LLMError(
                        "LLM returned an empty response "
                        f"(finish_reason={choice.get('finish_reason')}, "
                        f"completion_tokens={usage.get('completion_tokens')}, "
                        f"reasoning_tokens={reasoning_tokens}, "
                        f"reasoning_chars={len(reasoning)})"
                    )
                return content.strip()
            except (httpx.HTTPError, KeyError, TypeError, ValueError, LLMError) as exc:
                last_error = exc
                logger.warning("LLM request failed (%s/%s): %s", attempt, self.settings.llm_max_attempts, exc)
                if attempt < self.settings.llm_max_attempts:
                    await asyncio.sleep(2 ** (attempt - 1))

        raise LLMError(f"LLM request failed after {self.settings.llm_max_attempts} attempts: {last_error}")
