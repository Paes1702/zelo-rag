import json
from collections.abc import AsyncIterator

import httpx

from app.providers.llm.base import LLMProvider


class OllamaLLMProvider(LLMProvider):
    def __init__(self, base_url: str, client: httpx.AsyncClient | None = None):
        self._base_url = base_url.rstrip("/")
        self._client = client or httpx.AsyncClient(timeout=60.0)

    async def stream_chat(
        self, messages: list[dict[str, str]], model: str, temperature: float
    ) -> AsyncIterator[str]:
        payload = {"model": model, "messages": messages, "temperature": temperature, "stream": True}
        async with self._client.stream(
            "POST", f"{self._base_url}/v1/chat/completions", json=payload
        ) as response:
            response.raise_for_status()
            async for line in response.aiter_lines():
                if not line.startswith("data: "):
                    continue
                data = line.removeprefix("data: ").strip()
                if data == "[DONE]":
                    break
                chunk = json.loads(data)
                delta = chunk["choices"][0]["delta"].get("content")
                if delta:
                    yield delta
