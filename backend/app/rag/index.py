"""Индексация документов: файл -> текст -> фрагменты -> эмбеддинги -> база.

Повторная загрузка того же файла (то же имя или тот же URL) заменяет старые фрагменты.
Если содержимое не изменилось (совпал SHA-256), ничего не пересчитывается. Если изменилась
только часть, эмбеддинги неизменённых фрагментов берутся из прошлой версии по хэшу текста:
обновили одну строку в прайсе - платите только за пару фрагментов.
"""
from __future__ import annotations

import asyncio
import hashlib
import ipaddress
import logging
import socket
from datetime import datetime, timezone
from urllib.parse import urlparse

import httpx
from sqlalchemy import delete, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from ..config import settings
from ..db import session_scope
from ..llm.polza import LLMError, get_client
from ..models import Chunk, Document, UsageEvent
from ..services.settings_store import ai_config
from . import search
from .embed import LOCAL_MODEL, embed_texts, to_blob
from .extract import ExtractError, extract, html_title, url_name
from .text import chunk_blocks, terms, text_hash

log = logging.getLogger("askdocs.index")
_tasks: set[asyncio.Task] = set()
_locks: dict[int, asyncio.Lock] = {}


def file_path(doc: Document):
    ext = {"pdf": ".pdf", "docx": ".docx", "xlsx": ".xlsx", "txt": ".txt", "url": ".html"}.get(doc.kind, ".bin")
    return settings.files_dir / doc.bot_id / f"{doc.id}{ext}"


async def add_document(s: AsyncSession, bot_id: str, name: str, kind: str, data: bytes,
                       source_url: str = "") -> tuple[Document, str]:
    """Создаёт или обновляет документ. Возвращает (документ, created | updated | unchanged)."""
    sha = hashlib.sha256(data).hexdigest()
    same = await s.scalar(select(Document).where(Document.bot_id == bot_id, Document.sha256 == sha))
    if same and same.status in ("ready", "indexing", "queued"):
        return same, "unchanged"
    cond = (Document.source_url == source_url) if source_url else (Document.name == name)
    doc = await s.scalar(select(Document).where(Document.bot_id == bot_id, Document.kind == kind, cond))
    status = "updated"
    if doc is None:
        doc = Document(bot_id=bot_id, name=name, kind=kind, source_url=source_url)
        s.add(doc)
        status = "created"
    else:
        doc.version += 1
    doc.sha256, doc.size, doc.status, doc.error = sha, len(data), "queued", ""
    doc.updated_at = datetime.now(timezone.utc)
    await s.flush()
    p = file_path(doc)
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_bytes(data)
    return doc, status


def schedule(doc_id: int) -> None:
    """Индексация в фоне (в тестах и при BACKGROUND_TASKS=0 вызывается напрямую через index_document)."""
    t = asyncio.create_task(index_document(doc_id))
    _tasks.add(t)
    t.add_done_callback(_tasks.discard)


async def index_document(doc_id: int) -> None:
    lock = _locks.setdefault(doc_id, asyncio.Lock())
    async with lock:
        try:
            await _index(doc_id)
        except Exception as exc:  # noqa: BLE001
            log.exception("Ошибка индексации документа %s", doc_id)
            msg = str(exc) if isinstance(exc, (ExtractError, LLMError)) else f"Внутренняя ошибка: {exc.__class__.__name__}"
            async with session_scope() as s:
                doc = await s.get(Document, doc_id)
                if doc:
                    doc.status, doc.error = "error", msg[:500]


async def _index(doc_id: int) -> None:
    async with session_scope() as s:
        doc = await s.get(Document, doc_id)
        if doc is None:
            return
        doc.status, doc.error = "indexing", ""
        ai = await ai_config(s)
        bot_id, kind, source_url = doc.bot_id, doc.kind, doc.source_url
        data = file_path(doc).read_bytes()
        old = (await s.execute(select(Chunk.text_hash, Chunk.embedding, Chunk.embed_model)
                               .where(Chunk.document_id == doc_id))).all()

    blocks, pages = await asyncio.to_thread(extract, kind, data, source_url)
    pieces = chunk_blocks(blocks, settings.chunk_tokens, settings.chunk_overlap)
    client = get_client(ai["api_key"])
    model = ai["embed_model"] if client else LOCAL_MODEL

    reuse = {h: e for h, e, m in old if e is not None and m == model}
    hashes = [text_hash(p.text) for p in pieces]
    todo = [i for i, h in enumerate(hashes) if h not in reuse]
    vectors: dict[int, bytes] = {}
    usage = None
    if todo:
        # в эмбеддинг добавляем название документа и раздел: так «Гарантия» находится даже по общему вопросу
        async with session_scope() as s:
            name = (await s.get(Document, doc_id)).name
        prefix = "" if model == LOCAL_MODEL else f"{name}. "
        inputs = [f"{prefix}{pieces[i].section}\n{pieces[i].text}".strip() for i in todo]
        vecs, model, usage = await embed_texts(inputs, client, model)
        vectors = {i: to_blob(v) for i, v in zip(todo, vecs)}

    async with session_scope() as s:
        doc = await s.get(Document, doc_id)
        if doc is None:
            return
        await s.execute(delete(Chunk).where(Chunk.document_id == doc_id))
        for i, p in enumerate(pieces):
            s.add(Chunk(document_id=doc_id, bot_id=bot_id, ord=i, text=p.text, text_hash=hashes[i],
                        page_from=p.page_from, page_to=p.page_to, section=p.section, tokens=p.tokens,
                        terms=" ".join(terms(f"{p.section} {p.section} {p.text}")),   # заголовок весит больше
                        embedding=vectors.get(i, reuse.get(hashes[i])), embed_model=model))
        doc.status = "ready"
        doc.pages = pages if kind == "pdf" else 0
        doc.chunks_count = len(pieces)
        doc.tokens = sum(p.tokens for p in pieces)
        doc.reused_chunks = len(pieces) - len(todo)
        doc.embed_model = model
        doc.indexed_at = datetime.now(timezone.utc)
        if usage and usage.tokens_in:
            s.add(UsageEvent(bot_id=bot_id, kind="embed", model=model, tokens_in=usage.tokens_in,
                             cost_rub=round(usage.cost_rub or 0, 6)))
    search.invalidate(bot_id)
    log.info("Документ %s проиндексирован: %s фрагментов (%s взято из прошлой версии)",
             doc_id, len(pieces), len(pieces) - len(todo))


async def reindex_bot(s: AsyncSession, bot_id: str) -> list[int]:
    ids = list((await s.scalars(select(Document.id).where(Document.bot_id == bot_id))).all())
    for d in await s.scalars(select(Document).where(Document.id.in_(ids))):
        d.status = "queued"
    return ids


async def delete_document(s: AsyncSession, doc: Document) -> None:
    bot_id = doc.bot_id
    try:
        file_path(doc).unlink(missing_ok=True)
    except OSError:
        pass
    await s.delete(doc)
    await s.flush()
    search.invalidate(bot_id)


async def models_in_use(s: AsyncSession, bot_id: str) -> dict[str, int]:
    rows = await s.execute(select(Chunk.embed_model, func.count()).where(Chunk.bot_id == bot_id)
                           .group_by(Chunk.embed_model))
    return {m: n for m, n in rows.all()}


# ---------- загрузка по ссылке ----------

class UrlError(Exception):
    pass


def _check_host(url: str) -> None:
    p = urlparse(url)
    if p.scheme not in ("http", "https") or not p.hostname:
        raise UrlError("Нужна ссылка вида https://site.ru/page")
    if settings.allow_private_urls:
        return
    try:
        infos = socket.getaddrinfo(p.hostname, None)
    except socket.gaierror:
        raise UrlError("Сайт не найден: проверьте адрес") from None
    for info in infos:
        ip = ipaddress.ip_address(info[4][0])
        if ip.is_private or ip.is_loopback or ip.is_link_local or ip.is_reserved:
            raise UrlError("Внутренние адреса загружать нельзя")


async def fetch_url(url: str, transport: httpx.AsyncBaseTransport | None = None) -> tuple[bytes, str]:
    """Скачивает страницу (до 5 МБ) и возвращает HTML и заголовок."""
    url = url.strip()
    if transport is None:
        await asyncio.to_thread(_check_host, url)
    async with httpx.AsyncClient(timeout=20, follow_redirects=True, transport=transport,
                                 headers={"User-Agent": "AskDocsBot/1.0 (+knowledge base indexer)"}) as c:
        try:
            r = await c.get(url)
        except httpx.HTTPError as exc:
            raise UrlError(f"Страница не открылась: {exc.__class__.__name__}") from exc
    if r.status_code >= 400:
        raise UrlError(f"Сайт ответил ошибкой {r.status_code}")
    ct = r.headers.get("content-type", "")
    if "html" not in ct and "text" not in ct:
        raise UrlError("По ссылке не веб-страница. PDF и другие файлы загрузите как файл")
    data = r.content[:5_000_000]
    return data, url_name(url, html_title(data))
