import json

import httpx
import pytest

from app.llm.polza import LLMError, PolzaClient


def sse(*chunks):
    return "".join(f"data: {json.dumps(c, ensure_ascii=False)}\n\n" for c in chunks) + "data: [DONE]\n\n"


async def test_embed_batches_and_usage():
    seen = []

    def handler(req: httpx.Request):
        body = json.loads(req.content)
        seen.append(body)
        assert req.headers["authorization"] == "Bearer k-123"
        assert req.url.path == "/api/v1/embeddings"
        data = [{"index": i, "embedding": [float(i), 1.0]} for i in range(len(body["input"]))]
        return httpx.Response(200, json={"data": data, "usage": {"prompt_tokens": 5, "cost_rub": 0.01}})

    c = PolzaClient("k-123", "https://polza.test/api/v1", transport=httpx.MockTransport(handler))
    vecs, usage = await c.embed([f"t{i}" for i in range(70)], "openai/text-embedding-3-small", 256)
    assert len(vecs) == 70 and len(seen) == 2
    assert seen[0]["dimensions"] == 256 and len(seen[0]["input"]) == 64
    assert usage.tokens_in == 10 and usage.cost_rub == pytest.approx(0.02)


async def test_embed_retries_on_429(monkeypatch):
    import app.llm.polza as mod

    async def no_sleep(_):
        return None
    monkeypatch.setattr(mod.asyncio, "sleep", no_sleep)
    calls = {"n": 0}

    def handler(req):
        calls["n"] += 1
        if calls["n"] == 1:
            return httpx.Response(429, headers={"retry-after": "1"}, json={"error": {"message": "slow down"}})
        return httpx.Response(200, json={"data": [{"index": 0, "embedding": [1.0]}], "usage": {"prompt_tokens": 1}})

    c = PolzaClient("k", "https://polza.test/api/v1", transport=httpx.MockTransport(handler))
    vecs, usage = await c.embed(["a"], "m")
    assert calls["n"] == 2 and vecs == [[1.0]]
    assert usage.cost_rub > 0          # cost_rub не пришёл: считаем по цене из настроек


async def test_embed_error_message():
    c = PolzaClient("bad", "https://polza.test/api/v1",
                    transport=httpx.MockTransport(lambda r: httpx.Response(401, json={"error": {"message": "Invalid key"}})))
    with pytest.raises(LLMError, match="401: Invalid key"):
        await c.embed(["a"], "m")


async def test_chat_stream_deltas_tools_usage():
    body = sse(
        {"choices": [{"delta": {"content": "Цена "}}]},
        {"choices": [{"delta": {"content": "640 ₽"}}]},
        {"choices": [{"delta": {"tool_calls": [{"index": 0, "id": "c1", "function": {"name": "create_lead", "arguments": "{\"phone\": \"+7"}}]}}]},
        {"choices": [{"delta": {"tool_calls": [{"index": 0, "function": {"arguments": "9210001234\", \"comment\": \"склад\"}"}}]}}]},
        {"choices": [], "usage": {"prompt_tokens": 1500, "completion_tokens": 40, "cost_rub": 0.028}},
    )

    def handler(req):
        p = json.loads(req.content)
        assert p["stream"] is True and p["stream_options"]["include_usage"] is True
        assert p["tools"][0]["function"]["name"] == "x" and p["tool_choice"] == "auto"
        return httpx.Response(200, text=body, headers={"content-type": "text/event-stream"})

    c = PolzaClient("k", "https://polza.test/api/v1", transport=httpx.MockTransport(handler))
    events = [e async for e in c.chat_stream([{"role": "user", "content": "?"}], "m",
                                             tools=[{"type": "function", "function": {"name": "x"}}])]
    assert "".join(e.text for e in events if e.type == "delta") == "Цена 640 ₽"
    tc = next(e for e in events if e.type == "tool_calls").tool_calls[0]
    assert tc["name"] == "create_lead" and tc["arguments"] == {"phone": "+79210001234", "comment": "склад"}
    u = events[-1].usage
    assert (u.tokens_in, u.tokens_out, u.cost_rub) == (1500, 40, 0.028)


async def test_chat_stream_http_error():
    c = PolzaClient("k", "https://polza.test/api/v1",
                    transport=httpx.MockTransport(lambda r: httpx.Response(402, json={"error": {"message": "Недостаточно средств"}})))
    with pytest.raises(LLMError, match="402"):
        async for _ in c.chat_stream([], "m"):
            pass


async def test_chat_stream_error_inside_stream():
    body = sse({"error": {"message": "provider failed"}})
    c = PolzaClient("k", "https://polza.test/api/v1",
                    transport=httpx.MockTransport(lambda r: httpx.Response(200, text=body)))
    with pytest.raises(LLMError, match="provider failed"):
        async for _ in c.chat_stream([], "m"):
            pass
