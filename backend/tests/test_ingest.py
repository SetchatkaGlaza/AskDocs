import io

import docx
import httpx
import pytest
from sqlalchemy import func, select

from app.api import admin as admin_api
from app.db import session_scope
from app.models import Chunk, Document
from app.rag import index as rag_index
from tests.conftest import ask

BOT = "promkarkas"


def make_docx(paragraphs: list[str]) -> bytes:
    d = docx.Document()
    d.add_heading("Сервис", 1)
    for p in paragraphs:
        d.add_paragraph(p)
    buf = io.BytesIO()
    d.save(buf)
    return buf.getvalue()


PARAS = [f"Пункт {i}. Сервисный центр завода обслуживает ворота, кран-балки и навесы. " * 6 for i in range(30)]


async def upload(client, name, data):
    return await client.post(f"/api/admin/bots/{BOT}/documents", files=[("files", (name, data))])


async def test_upload_index_reupload_and_delete(admin):
    original = make_docx(PARAS)
    r = await upload(admin, "Сервис.docx", original)
    item = r.json()["items"][0]
    assert item["result"] == "created"
    doc = item["document"]
    assert doc["status"] == "ready" and doc["chunks"] >= 2 and doc["embed_model"] == "local/hash-768"

    # тот же файл ещё раз: ничего не пересчитывается
    r = await upload(admin, "Сервис.docx", original)
    assert r.json()["items"][0]["result"] == "unchanged"

    # изменили последний абзац: старые фрагменты заменены, эмбеддинги неизменённых взяты из прошлой версии
    changed = PARAS[:-1] + ["Новый пункт: обслуживание секционных ворот 4 500 ₽ за выезд."]
    r = await upload(admin, "Сервис.docx", make_docx(changed))
    item = r.json()["items"][0]
    assert item["result"] == "updated"
    d2 = item["document"]
    assert d2["id"] == doc["id"] and d2["version"] == 2 and d2["reused"] >= 1
    async with session_scope() as s:
        n = await s.scalar(select(func.count(Chunk.id)).where(Chunk.document_id == doc["id"]))
        assert n == d2["chunks"]
        texts = " ".join(await s.scalars(select(Chunk.text).where(Chunk.document_id == doc["id"])))
        assert "4 500 ₽ за выезд" in texts

    _, events, answer = await ask(admin, "Сколько стоит обслуживание секционных ворот?")
    assert "4 500 ₽" in answer

    r = await admin.get(f"/api/admin/documents/{doc['id']}/chunks")
    assert r.status_code == 200 and r.json()["chunks"][0]["source"].startswith("Сервис.docx")
    r = await admin.get(f"/api/admin/documents/{doc['id']}/file")
    assert r.status_code == 200 and r.content[:2] == b"PK"

    assert (await admin.delete(f"/api/admin/documents/{doc['id']}")).status_code == 204
    async with session_scope() as s:
        assert await s.scalar(select(func.count(Chunk.id)).where(Chunk.document_id == doc["id"])) == 0
    _, events, answer = await ask(admin, "Сколько стоит обслуживание секционных ворот?")
    assert "4 500" not in answer


async def test_upload_rejects_bad_files(admin):
    r = await upload(admin, "virus.exe", b"MZ")
    assert r.json()["items"][0]["result"] == "error"
    r = await upload(admin, "empty.pdf", b"")
    assert r.json()["items"][0]["error"] == "Пустой файл"


async def test_broken_file_gets_error_status(admin):
    r = await upload(admin, "broken.docx", b"PK\x03\x04 definitely not docx")
    doc = r.json()["items"][0]["document"]
    assert doc["status"] == "error" and doc["error"]
    docs = (await admin.get(f"/api/admin/bots/{BOT}/documents")).json()
    assert next(d for d in docs if d["id"] == doc["id"])["status"] == "error"
    await admin.delete(f"/api/admin/documents/{doc['id']}")


async def test_upload_size_limit(admin, monkeypatch):
    from app.config import settings
    monkeypatch.setattr(settings, "max_upload_mb", 0)
    r = await upload(admin, "big.txt", b"x" * 10)
    assert "больше" in r.json()["items"][0]["error"]


async def test_add_url_with_mock_transport(admin, monkeypatch):
    html = ("<html><head><title>Монтаж ворот</title></head><body><main><h2>Монтаж ворот</h2>"
            "<p>Монтаж секционных ворот выполняем за 1 день, цена от 9 900 ₽.</p></main></body></html>")
    monkeypatch.setattr(admin_api, "_url_transport", httpx.MockTransport(
        lambda r: httpx.Response(200, text=html, headers={"content-type": "text/html; charset=utf-8"})))
    r = await admin.post(f"/api/admin/bots/{BOT}/documents/url", json={"url": "https://promkarkas.example/gates"})
    assert r.status_code == 200
    d = r.json()["document"]
    assert d["kind"] == "url" and d["name"] == "Монтаж ворот" and d["status"] == "ready"
    r = await admin.post(f"/api/admin/bots/{BOT}/documents/url", json={"url": "https://promkarkas.example/gates"})
    assert r.json()["result"] == "unchanged"
    await admin.delete(f"/api/admin/documents/{d['id']}")


async def test_url_non_html_and_errors(admin, monkeypatch):
    monkeypatch.setattr(admin_api, "_url_transport", httpx.MockTransport(
        lambda r: httpx.Response(200, content=b"%PDF", headers={"content-type": "application/pdf"})))
    r = await admin.post(f"/api/admin/bots/{BOT}/documents/url", json={"url": "https://x.example/a.pdf"})
    assert r.status_code == 422 and "загрузите как файл" in r.json()["detail"]
    monkeypatch.setattr(admin_api, "_url_transport", httpx.MockTransport(lambda r: httpx.Response(404)))
    r = await admin.post(f"/api/admin/bots/{BOT}/documents/url", json={"url": "https://x.example/none"})
    assert r.status_code == 422 and "404" in r.json()["detail"]


@pytest.mark.parametrize("url", ["http://127.0.0.1:8040/admin", "http://localhost/", "ftp://example.com/x",
                                 "http://192.168.1.1/"])
async def test_url_guard_blocks_internal(url):
    with pytest.raises(rag_index.UrlError):
        await rag_index.fetch_url(url)


async def test_reindex_document_and_bot(admin):
    async with session_scope() as s:
        doc_id = await s.scalar(select(Document.id).where(Document.kind == "pdf"))
    r = await admin.post(f"/api/admin/documents/{doc_id}/reindex")
    assert r.json()["status"] == "ready" and r.json()["reused"] == r.json()["chunks"], r.json()
    r = await admin.post(f"/api/admin/bots/{BOT}/reindex")
    assert r.json()["queued"] >= 4
    docs = (await admin.get(f"/api/admin/bots/{BOT}/documents")).json()
    assert all(d["status"] == "ready" for d in docs)


async def test_polza_embeddings_used_when_key_present(admin, fake_llm, monkeypatch):
    """С ключом эмбеддинги считает Polza (здесь подставная модель) и расход пишется в учёт."""
    llm = fake_llm()
    monkeypatch.setattr(rag_index, "get_client", lambda key=None: llm)
    r = await upload(admin, "polza.txt", "# Тест\nУникальная строка про оцинкованные водостоки 777 ₽.".encode())
    d = r.json()["items"][0]["document"]
    assert d["embed_model"] == "openai/text-embedding-3-small"
    assert llm.embedded and "водостоки" in llm.embedded[0]
    sys = (await admin.get("/api/admin/system")).json()
    assert sys["needs_reindex"] is True          # в базе смешаны модели: админка предложит переиндексацию
    await admin.delete(f"/api/admin/documents/{d['id']}")
