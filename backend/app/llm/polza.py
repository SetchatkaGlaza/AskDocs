"""Клиент Polza AI (OpenAI-совместимый API): эмбеддинги и чат со стримингом и вызовом функций.

Документация: https://polza.ai/docs. Базовый адрес https://polza.ai/api/v1, ключ в заголовке
Authorization: Bearer. В ответе usage приходит готовая стоимость в рублях (cost_rub).
"""
from __future__ import annotations

import asyncio
import json
import logging
from dataclasses import dataclass, field
from typing import AsyncIterator

import httpx

from ..config import settings

log = logging.getLogger("askdocs.polza")


class LLMError(Exception):
    def __init__(self, message: str, status: int = 0):
        super().__init__(message)
        self.status = status


@dataclass
class Usage:
    tokens_in: int = 0
    tokens_out: int = 0
    cost_rub: float | None = None

    @classmethod
    def parse(cls, u: dict | None) -> Usage:
        u = u or {}
        cost = u.get("cost_rub", u.get("cost"))
        return cls(int(u.get("prompt_tokens") or 0), int(u.get("completion_tokens") or 0),
                   float(cost) if cost is not None else None)


@dataclass
class ChatEvent:
    type: str                      # delta | tool_calls | usage
    text: str = ""
    tool_calls: list[dict] = field(default_factory=list)
    usage: Usage | None = None


def _error_text(r: httpx.Response) -> str:
    try:
        d = r.json()
        e = d.get("error") or d
        msg = e.get("message") if isinstance(e, dict) else str(e)
        return f"{r.status_code}: {msg or r.text[:200]}"
    except Exception:  # noqa: BLE001
        return f"{r.status_code}: {r.text[:200]}"


class PolzaClient:
    def __init__(self, api_key: str, base_url: str | None = None, transport: httpx.AsyncBaseTransport | None = None):
        self.api_key = api_key
        self.base_url = (base_url or settings.polza_base_url).rstrip("/")
        self.transport = transport

    def _client(self) -> httpx.AsyncClient:
        return httpx.AsyncClient(base_url=self.base_url, timeout=settings.llm_timeout, transport=self.transport,
                                 headers={"Authorization": f"Bearer {self.api_key}"})

    async def embed(self, texts: list[str], model: str, dimensions: int = 0) -> tuple[list[list[float]], Usage]:
        """Эмбеддинги пачками по 64 текста. Повтор при 429/5xx с учётом Retry-After."""
        vectors: list[list[float]] = []
        total = Usage(cost_rub=0.0)
        async with self._client() as c:
            for i in range(0, len(texts), 64):
                body: dict = {"model": model, "input": texts[i:i + 64], "encoding_format": "float"}
                if dimensions:
                    body["dimensions"] = dimensions
                r = await self._post_retry(c, "/embeddings", body)
                d = r.json()
                items = sorted(d.get("data") or [], key=lambda x: x.get("index", 0))
                if len(items) != len(body["input"]):
                    raise LLMError("Polza вернула не все эмбеддинги")
                vectors += [x["embedding"] for x in items]
                u = Usage.parse(d.get("usage"))
                total.tokens_in += u.tokens_in
                total.cost_rub = (total.cost_rub or 0) + (u.cost_rub if u.cost_rub is not None
                                                          else u.tokens_in * settings.embed_price / 1e6)
        return vectors, total

    async def _post_retry(self, c: httpx.AsyncClient, path: str, body: dict, tries: int = 3) -> httpx.Response:
        for attempt in range(tries):
            try:
                r = await c.post(path, json=body)
            except httpx.HTTPError as exc:
                if attempt == tries - 1:
                    raise LLMError(f"Polza недоступна: {exc.__class__.__name__}") from exc
                await asyncio.sleep(1.5 * (attempt + 1))
                continue
            if r.status_code == 200:
                return r
            if r.status_code in (429, 500, 502, 503, 504) and attempt < tries - 1:
                wait = float(r.headers.get("retry-after") or 2 * (attempt + 1))
                await asyncio.sleep(min(wait, 10))
                continue
            raise LLMError(_error_text(r), r.status_code)
        raise LLMError("Polza не ответила")

    async def chat_stream(self, messages: list[dict], model: str, tools: list[dict] | None = None,
                          max_tokens: int = 700, temperature: float = 0.2) -> AsyncIterator[ChatEvent]:
        body: dict = {"model": model, "messages": messages, "stream": True, "max_tokens": max_tokens,
                      "temperature": temperature, "stream_options": {"include_usage": True}}
        if tools:
            body["tools"] = tools
            body["tool_choice"] = "auto"
        calls: dict[int, dict] = {}
        usage: Usage | None = None
        async with self._client() as c:
            async with c.stream("POST", "/chat/completions", json=body) as r:
                if r.status_code != 200:
                    await r.aread()
                    raise LLMError(_error_text(r), r.status_code)
                async for line in r.aiter_lines():
                    if not line.startswith("data:"):
                        continue
                    data = line[5:].strip()
                    if data == "[DONE]":
                        break
                    try:
                        chunk = json.loads(data)
                    except json.JSONDecodeError:
                        continue
                    if chunk.get("error"):
                        raise LLMError(str(chunk["error"].get("message", chunk["error"])))
                    if chunk.get("usage"):
                        usage = Usage.parse(chunk["usage"])
                    for ch in chunk.get("choices") or []:
                        delta = ch.get("delta") or {}
                        if delta.get("content"):
                            yield ChatEvent("delta", text=delta["content"])
                        for tc in delta.get("tool_calls") or []:
                            slot = calls.setdefault(tc.get("index", 0), {"id": "", "name": "", "arguments": ""})
                            slot["id"] = tc.get("id") or slot["id"]
                            fn = tc.get("function") or {}
                            slot["name"] += fn.get("name") or ""
                            slot["arguments"] += fn.get("arguments") or ""
        if calls:
            out = []
            for slot in calls.values():
                try:
                    args = json.loads(slot["arguments"] or "{}")
                except json.JSONDecodeError:
                    args = {}
                out.append({"id": slot["id"], "name": slot["name"], "arguments": args})
            yield ChatEvent("tool_calls", tool_calls=out)
        yield ChatEvent("usage", usage=usage or Usage())

    async def models(self, kind: str = "chat") -> list[dict]:
        async with httpx.AsyncClient(timeout=20, transport=self.transport) as c:
            r = await c.get(f"{self.base_url}/models", params={"type": kind})
            r.raise_for_status()
            return r.json().get("data") or []


def get_client(api_key: str | None = None) -> PolzaClient | None:
    key = api_key if api_key is not None else settings.polza_api_key
    return PolzaClient(key) if key else None
