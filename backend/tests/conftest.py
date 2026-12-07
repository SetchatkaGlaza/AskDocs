"""Общие фикстуры: временная база с демо-ботом и документами, клиент API, поддельная модель."""
from __future__ import annotations

import os
import shutil
import tempfile

_TMP = tempfile.mkdtemp(prefix="askdocs-test-")
os.environ["DATA_DIR"] = _TMP
# Тесты никогда не берут DATABASE_URL и ключ из .env: только TEST_DATABASE_URL (в CI это PostgreSQL)
os.environ["DATABASE_URL"] = os.environ.get("TEST_DATABASE_URL", "")
os.environ["POLZA_API_KEY"] = ""
os.environ["SEED_DEMO"] = "0"
os.environ["BACKGROUND_TASKS"] = "0"
os.environ["TG_BOT_TOKEN"] = ""
os.environ["TG_CHAT_ID"] = ""
os.environ["JWT_SECRET"] = "test-secret-test-secret-test-secret"
os.environ["PUBLIC_URL"] = "http://test"

import json  # noqa: E402

import httpx  # noqa: E402
import pytest  # noqa: E402

from app.llm.polza import ChatEvent, Usage  # noqa: E402
from app.main import app  # noqa: E402
from app.rag.embed import local_vector  # noqa: E402
from app.seed import reset_demo  # noqa: E402
from app.services import chat, guard  # noqa: E402


@pytest.fixture(scope="session", autouse=True)
async def application():
    async with app.router.lifespan_context(app):
        await reset_demo()
        yield app
    shutil.rmtree(_TMP, ignore_errors=True)


@pytest.fixture(autouse=True)
def _clean_limits():
    guard.limiter.reset()
    yield
    guard.limiter.reset()


@pytest.fixture
async def client():
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test") as c:
        yield c


@pytest.fixture
async def admin(client):
    r = await client.post("/api/auth/login", json={"login": "admin", "password": "admin123"})
    assert r.status_code == 200
    client.headers["Authorization"] = f"Bearer {r.json()['token']}"
    return client


class FakeLLM:
    """Подставная модель: отдаёт заранее заданные события и запоминает, что ей прислали."""

    def __init__(self, text: str = "Ответ по документам.", tool_calls: list | None = None,
                 usage: Usage | None = None, error: Exception | None = None):
        self.text, self.tool_calls, self.error = text, tool_calls or [], error
        self.usage = usage or Usage(1200, 80, 0.03)
        self.calls: list[dict] = []
        self.embedded: list[str] = []

    async def embed(self, texts, model, dimensions=0):
        self.embedded += texts
        return [local_vector(t).tolist() for t in texts], Usage(len(texts) * 10, 0, 0.0001)

    async def chat_stream(self, messages, model, tools=None, max_tokens=700, temperature=0.2):
        self.calls.append({"messages": messages, "model": model, "tools": tools})
        if self.error:
            raise self.error
        for i in range(0, len(self.text), 12):
            yield ChatEvent("delta", text=self.text[i:i + 12])
        if self.tool_calls:
            yield ChatEvent("tool_calls", tool_calls=self.tool_calls)
        yield ChatEvent("usage", usage=self.usage)


@pytest.fixture
def fake_llm(monkeypatch):
    def install(**kw) -> FakeLLM:
        llm = FakeLLM(**kw)
        monkeypatch.setattr(chat, "client_factory", lambda key=None: llm)
        return llm
    return install


def parse_sse(body: str) -> list[dict]:
    out = []
    for block in body.split("\n\n"):
        for line in block.splitlines():
            if line.startswith("data:"):
                out.append(json.loads(line[5:].strip()))
    return out


async def ask(client, text: str, conv: str | None = None, bot: str = "promkarkas", ip: str = "10.0.0.1"):
    r = await client.post(f"/api/v1/bots/{bot}/chat", json={"message": text, "conversation_id": conv},
                          headers={"X-Forwarded-For": ip})
    events = parse_sse(r.text) if r.status_code == 200 else []
    answer = "".join(e["text"] for e in events if e["type"] == "delta")
    for e in events:
        if e["type"] == "replace":
            answer = e["text"]
    return r, events, answer
