"""API админки: база знаний, песочница поиска, диалоги, заявки, расход, настройки."""
from __future__ import annotations

import csv
import io
import re
import time
from datetime import datetime, timezone

from fastapi import APIRouter, Depends, File, HTTPException, Query, UploadFile
from fastapi.responses import FileResponse, Response
from pydantic import BaseModel, Field
from sqlalchemy import func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from ..config import settings
from ..db import get_session
from ..llm import polza
from ..models import Bot, Chunk, Conversation, Document, Lead, Message
from ..rag import index as rag_index
from ..rag import search as rag_search
from ..rag.embed import LOCAL_MODEL
from ..rag.extract import kind_for
from ..services import chat, leads, notify, stats
from ..services.settings_store import (BOT_DEFAULTS, ai_config, bot_config, get_setting, mask_key, put_setting,
                                       threshold_for)
from .deps import Admin

router = APIRouter(prefix="/api/admin", dependencies=[Admin], tags=["admin"])


async def _bot(s: AsyncSession, bot_id: str) -> Bot:
    bot = await s.get(Bot, bot_id)
    if not bot:
        raise HTTPException(404, "Бот не найден")
    return bot


def _iso(dt: datetime | None) -> str | None:
    if dt is None:
        return None
    return (dt if dt.tzinfo else dt.replace(tzinfo=timezone.utc)).isoformat()


# ---------- система и сводка ----------

@router.get("/system")
async def system(s: AsyncSession = Depends(get_session)):
    ai = await ai_config(s)
    bots = list(await s.scalars(select(Bot).order_by(Bot.created_at)))
    used_today = await chat.tokens_today(s)
    models = {}
    for b in bots:
        models.update(await rag_index.models_in_use(s, b.id))
    expected = ai["embed_model"] if ai["api_key"] else LOCAL_MODEL
    return {
        "mode": "polza" if ai["api_key"] else "demo",
        "key_source": ai["key_source"],
        "chat_model": ai["chat_model"], "embed_model": ai["embed_model"],
        "index_models": models,
        "needs_reindex": any(m != expected for m in models),
        "budget": ai["daily_token_budget"], "used_today": used_today,
        "over_budget": used_today >= ai["daily_token_budget"],
        "bots": [{"id": b.id, "name": b.name} for b in bots],
        "public_url": settings.base_url,
        "limits": {"history": settings.history_messages, "rate": settings.rate_limit_messages,
                   "window": settings.rate_limit_window_sec, "chunk_tokens": settings.chunk_tokens,
                   "chunk_overlap": settings.chunk_overlap, "top_k": settings.top_k},
    }


@router.get("/overview")
async def overview(bot: str | None = None, days: int = Query(30, ge=7, le=90), s: AsyncSession = Depends(get_session)):
    return await stats.overview(s, bot, days)


@router.get("/usage")
async def usage(bot: str | None = None, days: int = Query(30, ge=7, le=90), s: AsyncSession = Depends(get_session)):
    data = await stats.usage(s, bot, days)
    ai = await ai_config(s)
    data["budget"] = ai["daily_token_budget"]
    return data


# ---------- боты и виджет ----------

class BotIn(BaseModel):
    name: str | None = Field(default=None, max_length=120)
    config: dict | None = None


def bot_out(b: Bot) -> dict:
    return {"id": b.id, "name": b.name, "config": bot_config(b), "created_at": _iso(b.created_at),
            "embed_code": f'<script src="{settings.base_url}/widget.js" data-bot="{b.id}" async></script>'}


@router.get("/bots")
async def bots(s: AsyncSession = Depends(get_session)):
    rows = await s.scalars(select(Bot).order_by(Bot.created_at))
    return [bot_out(b) for b in rows]


@router.get("/bots/{bot_id}")
async def bot_get(bot_id: str, s: AsyncSession = Depends(get_session)):
    return bot_out(await _bot(s, bot_id))


_COLOR = re.compile(r"^#[0-9a-fA-F]{6}$")


@router.put("/bots/{bot_id}")
async def bot_put(bot_id: str, body: BotIn, s: AsyncSession = Depends(get_session)):
    bot = await _bot(s, bot_id)
    if body.name is not None and body.name.strip():
        bot.name = body.name.strip()
    if body.config is not None:
        cfg = {k: v for k, v in body.config.items() if k in BOT_DEFAULTS}
        if "color" in cfg and not _COLOR.match(str(cfg["color"])):
            raise HTTPException(422, "Цвет в формате #RRGGBB")
        if "suggestions" in cfg:
            cfg["suggestions"] = [str(x).strip()[:80] for x in (cfg["suggestions"] or []) if str(x).strip()][:6]
        if "avatar" in cfg and cfg["avatar"] and len(str(cfg["avatar"])) > 300_000:
            raise HTTPException(422, "Аватар слишком большой: до 200 КБ")
        for k in ("greeting", "unanswered_text", "extra_prompt"):
            if k in cfg:
                cfg[k] = str(cfg[k])[:1500]
        bot.config = {**(bot.config or {}), **cfg}
    await s.flush()
    return bot_out(bot)


class BotCreate(BaseModel):
    id: str = Field(pattern=r"^[a-z0-9][a-z0-9-]{1,38}$")
    name: str = Field(min_length=1, max_length=120)


@router.post("/bots", status_code=201)
async def bot_create(body: BotCreate, s: AsyncSession = Depends(get_session)):
    if await s.get(Bot, body.id):
        raise HTTPException(409, "Бот с таким id уже есть")
    bot = Bot(id=body.id, name=body.name, config={"company": body.name})
    s.add(bot)
    await s.flush()
    return bot_out(bot)


# ---------- база знаний ----------

def doc_out(d: Document) -> dict:
    return {"id": d.id, "bot_id": d.bot_id, "name": d.name, "kind": d.kind, "source_url": d.source_url,
            "size": d.size, "status": d.status, "error": d.error, "pages": d.pages, "chunks": d.chunks_count,
            "tokens": d.tokens, "reused": d.reused_chunks, "version": d.version, "embed_model": d.embed_model,
            "sha256": d.sha256[:12], "created_at": _iso(d.created_at), "updated_at": _iso(d.updated_at),
            "indexed_at": _iso(d.indexed_at)}


@router.get("/bots/{bot_id}/documents")
async def documents(bot_id: str, s: AsyncSession = Depends(get_session)):
    await _bot(s, bot_id)
    rows = await s.scalars(select(Document).where(Document.bot_id == bot_id).order_by(Document.updated_at.desc()))
    return [doc_out(d) for d in rows]


async def _run_index(doc_ids: list[int]) -> None:
    if settings.background_tasks:
        for i in doc_ids:
            rag_index.schedule(i)
    else:
        for i in doc_ids:
            await rag_index.index_document(i)


@router.post("/bots/{bot_id}/documents")
async def upload(bot_id: str, files: list[UploadFile] = File(...), s: AsyncSession = Depends(get_session)):
    """Загрузка PDF, DOCX, XLSX, TXT/MD. Файл с тем же именем заменяет прошлую версию."""
    await _bot(s, bot_id)
    out, todo = [], []
    limit = settings.max_upload_mb * 1024 * 1024
    for f in files:
        name = (f.filename or "file").replace("\\", "/").rsplit("/", 1)[-1][:255]
        kind = kind_for(name)
        if kind is None or kind == "url":
            out.append({"name": name, "result": "error", "error": "Поддерживаются PDF, DOCX, XLSX, TXT и MD"})
            continue
        data = await f.read(limit + 1)
        if len(data) > limit:
            out.append({"name": name, "result": "error", "error": f"Файл больше {settings.max_upload_mb} МБ"})
            continue
        if not data:
            out.append({"name": name, "result": "error", "error": "Пустой файл"})
            continue
        doc, result = await rag_index.add_document(s, bot_id, name, kind, data)
        out.append({"name": name, "result": result, "document": doc_out(doc)})
        if result != "unchanged":
            todo.append(doc.id)
    await s.commit()
    await _run_index(todo)
    if not settings.background_tasks:
        for item in out:
            if item.get("document"):
                d = await s.get(Document, item["document"]["id"])
                await s.refresh(d)
                item["document"] = doc_out(d)
    return {"items": out}


class UrlIn(BaseModel):
    url: str = Field(min_length=8, max_length=1000)


@router.post("/bots/{bot_id}/documents/url")
async def add_url(bot_id: str, body: UrlIn, s: AsyncSession = Depends(get_session)):
    await _bot(s, bot_id)
    try:
        data, title = await rag_index.fetch_url(body.url, transport=_url_transport)
    except rag_index.UrlError as exc:
        raise HTTPException(422, str(exc)) from None
    doc, result = await rag_index.add_document(s, bot_id, title, "url", data, source_url=body.url.strip())
    await s.commit()
    if result != "unchanged":
        await _run_index([doc.id])
        await s.refresh(doc)
    return {"result": result, "document": doc_out(doc)}


_url_transport = None      # тесты подставляют сюда MockTransport


@router.get("/documents/{doc_id}/chunks")
async def chunks(doc_id: int, q: str = "", s: AsyncSession = Depends(get_session)):
    doc = await s.get(Document, doc_id)
    if not doc:
        raise HTTPException(404, "Документ не найден")
    stmt = select(Chunk).where(Chunk.document_id == doc_id).order_by(Chunk.ord)
    if q:
        stmt = stmt.where(Chunk.text.ilike(f"%{q}%"))
    rows = await s.scalars(stmt)
    return {"document": doc_out(doc),
            "chunks": [{"id": c.id, "ord": c.ord, "text": c.text, "tokens": c.tokens, "section": c.section,
                        "page_from": c.page_from, "page_to": c.page_to, "embed_model": c.embed_model,
                        "source": rag_search.source_label(doc.name, doc.kind, c.page_from, c.page_to, c.section),
                        "has_vector": c.embedding is not None} for c in rows]}


@router.get("/documents/{doc_id}/file")
async def doc_file(doc_id: int, s: AsyncSession = Depends(get_session)):
    doc = await s.get(Document, doc_id)
    if not doc:
        raise HTTPException(404, "Документ не найден")
    p = rag_index.file_path(doc)
    if not p.exists():
        raise HTTPException(404, "Файл не сохранился")
    name = doc.name if doc.kind != "url" else f"{doc.id}.html"
    return FileResponse(p, filename=name)


@router.post("/documents/{doc_id}/reindex")
async def reindex_doc(doc_id: int, s: AsyncSession = Depends(get_session)):
    doc = await s.get(Document, doc_id)
    if not doc:
        raise HTTPException(404, "Документ не найден")
    doc.status = "queued"
    await s.commit()
    await _run_index([doc_id])
    await s.refresh(doc)
    return doc_out(doc)


@router.post("/bots/{bot_id}/reindex")
async def reindex_bot(bot_id: str, s: AsyncSession = Depends(get_session)):
    await _bot(s, bot_id)
    ids = await rag_index.reindex_bot(s, bot_id)
    await s.commit()
    await _run_index(ids)
    return {"queued": len(ids)}


@router.delete("/documents/{doc_id}", status_code=204)
async def delete_doc(doc_id: int, s: AsyncSession = Depends(get_session)):
    doc = await s.get(Document, doc_id)
    if not doc:
        raise HTTPException(404, "Документ не найден")
    await rag_index.delete_document(s, doc)


# ---------- песочница поиска ----------

class SearchIn(BaseModel):
    query: str = Field(min_length=1, max_length=1000)
    k: int = Field(default=8, ge=1, le=20)
    threshold: float | None = Field(default=None, ge=0, le=1)


@router.post("/bots/{bot_id}/search")
async def sandbox(bot_id: str, body: SearchIn, s: AsyncSession = Depends(get_session)):
    """Какие фрагменты найдёт бот на этот вопрос и с какой оценкой. Ничего не записывает в диалоги."""
    await _bot(s, bot_id)
    ai = await ai_config(s)
    idx = await rag_search.load_index(s, bot_id)
    thr = body.threshold if body.threshold is not None else threshold_for(ai, idx.main_model)
    client = chat.client_factory(ai["api_key"])
    t0 = time.perf_counter()
    try:
        hits, info = await rag_search.search(s, bot_id, body.query, client, body.k, thr)
    except polza.LLMError as exc:
        raise HTTPException(502, f"Polza: {exc}") from None
    ms = round((time.perf_counter() - t0) * 1000)
    passed = [h for h in hits if h.passed]
    return {"query": body.query, "threshold": thr, "auto_threshold": threshold_for({**ai, "threshold": 0}, idx.main_model),
            "mode": info["mode"], "model": info["model"], "chunks_total": info["chunks"], "ms": ms,
            "would_answer": bool(passed), "preview": chat.local_answer(body.query, hits) if passed else "",
            "sources": chat.pick_sources(hits), "hits": [h.as_dict() for h in hits]}


# ---------- диалоги ----------

@router.get("/conversations")
async def conversations(bot: str | None = None, filter: str = "", q: str = "", page: int = Query(1, ge=1),
                        size: int = Query(25, ge=1, le=100), s: AsyncSession = Depends(get_session)):
    stmt = select(Conversation)
    if bot:
        stmt = stmt.where(Conversation.bot_id == bot)
    if filter == "unanswered":
        stmt = stmt.where(Conversation.unanswered > 0)
    elif filter == "leads":
        stmt = stmt.where(Conversation.has_lead.is_(True))
    elif filter == "flagged":
        stmt = stmt.where(Conversation.flagged.is_(True))
    if q:
        sub = select(Message.conversation_id).where(Message.text.ilike(f"%{q}%"))
        stmt = stmt.where(or_(Conversation.id.in_(sub), Conversation.first_question.ilike(f"%{q}%")))
    total = await s.scalar(select(func.count()).select_from(stmt.subquery()))
    rows = await s.scalars(stmt.order_by(Conversation.last_at.desc()).offset((page - 1) * size).limit(size))
    counts = {k: await s.scalar(select(func.count(Conversation.id)).where(*([Conversation.bot_id == bot] if bot else []), cond))
              for k, cond in (("all", Conversation.id.isnot(None)), ("unanswered", Conversation.unanswered > 0),
                              ("leads", Conversation.has_lead.is_(True)), ("flagged", Conversation.flagged.is_(True)))}
    return {"total": total, "page": page, "size": size, "counts": counts,
            "items": [{"id": c.id, "bot_id": c.bot_id, "first_question": c.first_question, "messages": c.messages_count,
                       "unanswered": c.unanswered, "has_lead": c.has_lead, "flagged": c.flagged,
                       "page_url": c.page_url, "started_at": _iso(c.started_at), "last_at": _iso(c.last_at)}
                      for c in rows]}


@router.get("/conversations/{conv_id}")
async def conversation(conv_id: str, s: AsyncSession = Depends(get_session)):
    c = await s.get(Conversation, conv_id)
    if not c:
        raise HTTPException(404, "Диалог не найден")
    msgs = await s.scalars(select(Message).where(Message.conversation_id == conv_id).order_by(Message.id))
    lead_rows = await s.scalars(select(Lead).where(Lead.conversation_id == conv_id))
    return {"id": c.id, "bot_id": c.bot_id, "page_url": c.page_url, "visitor": c.visitor, "flagged": c.flagged,
            "started_at": _iso(c.started_at), "last_at": _iso(c.last_at), "unanswered": c.unanswered,
            "leads": [lead_out(x) for x in lead_rows],
            "messages": [{"id": m.id, "role": m.role, "text": m.text, "sources": m.sources or [], "answered": m.answered,
                          "score": m.score, "mode": m.mode, "tokens_in": m.tokens_in, "tokens_out": m.tokens_out,
                          "cost": m.cost_rub, "created_at": _iso(m.created_at)} for m in msgs]}


@router.delete("/conversations/{conv_id}", status_code=204)
async def conversation_delete(conv_id: str, s: AsyncSession = Depends(get_session)):
    c = await s.get(Conversation, conv_id)
    if not c:
        raise HTTPException(404, "Диалог не найден")
    await s.delete(c)


# ---------- заявки ----------

def lead_out(x: Lead) -> dict:
    return {"id": x.id, "bot_id": x.bot_id, "conversation_id": x.conversation_id, "name": x.name, "phone": x.phone,
            "email": x.email, "comment": x.comment, "source": x.source, "status": x.status, "note": x.note,
            "tg_sent": x.tg_sent, "created_at": _iso(x.created_at)}


def _lead_query(bot: str | None, status: str, q: str):
    stmt = select(Lead)
    if bot:
        stmt = stmt.where(Lead.bot_id == bot)
    if status:
        stmt = stmt.where(Lead.status == status)
    if q:
        like = f"%{q}%"
        stmt = stmt.where(or_(Lead.name.ilike(like), Lead.phone.ilike(like), Lead.email.ilike(like),
                              Lead.comment.ilike(like)))
    return stmt


@router.get("/leads")
async def leads_list(bot: str | None = None, status: str = "", q: str = "", page: int = Query(1, ge=1),
                     size: int = Query(25, ge=1, le=200), s: AsyncSession = Depends(get_session)):
    stmt = _lead_query(bot, status, q)
    total = await s.scalar(select(func.count()).select_from(stmt.subquery()))
    rows = await s.scalars(stmt.order_by(Lead.created_at.desc()).offset((page - 1) * size).limit(size))
    by_status = dict((await s.execute(select(Lead.status, func.count()).where(*([Lead.bot_id == bot] if bot else []))
                                      .group_by(Lead.status))).all())
    return {"total": total, "page": page, "size": size, "by_status": by_status, "items": [lead_out(x) for x in rows]}


@router.get("/leads/{lead_id}")
async def lead_get(lead_id: int, s: AsyncSession = Depends(get_session)):
    """Заявка и переписка, из которой она пришла: менеджер видит, что именно спрашивал клиент."""
    x = await s.get(Lead, lead_id)
    if not x:
        raise HTTPException(404, "Заявка не найдена")
    msgs = []
    if x.conversation_id:
        rows = await s.scalars(select(Message).where(Message.conversation_id == x.conversation_id).order_by(Message.id))
        msgs = [{"role": m.role, "text": m.text, "answered": m.answered, "sources": m.sources or [],
                 "created_at": _iso(m.created_at)} for m in rows]
    return {**lead_out(x), "messages": msgs}


class LeadPatch(BaseModel):
    status: str | None = Field(default=None, pattern=r"^(new|work|won|lost)$")
    note: str | None = Field(default=None, max_length=2000)


@router.patch("/leads/{lead_id}")
async def lead_patch(lead_id: int, body: LeadPatch, s: AsyncSession = Depends(get_session)):
    x = await s.get(Lead, lead_id)
    if not x:
        raise HTTPException(404, "Заявка не найдена")
    if body.status:
        x.status = body.status
    if body.note is not None:
        x.note = body.note
    await s.flush()
    return lead_out(x)


@router.post("/leads/{lead_id}/telegram")
async def lead_resend(lead_id: int, s: AsyncSession = Depends(get_session)):
    x = await s.get(Lead, lead_id)
    if not x:
        raise HTTPException(404, "Заявка не найдена")
    cfg = await get_setting(s, "notify")
    if not (cfg.get("tg_bot_token") and cfg.get("tg_chat_id")):
        raise HTTPException(422, "Telegram не настроен: укажите токен бота и chat_id в настройках")
    await s.commit()
    ok = await leads.notify_lead(lead_id)
    if not ok:
        raise HTTPException(502, "Telegram не принял сообщение: проверьте токен, chat_id и что бот добавлен в чат")
    return {"ok": True}


STATUS_RU = {"new": "Новая", "work": "В работе", "won": "Сделка", "lost": "Отказ"}


@router.get("/leads.csv")
async def leads_csv(bot: str | None = None, status: str = "", q: str = "", s: AsyncSession = Depends(get_session)):
    rows = await s.scalars(_lead_query(bot, status, q).order_by(Lead.created_at.desc()))
    buf = io.StringIO()
    w = csv.writer(buf, delimiter=";")
    w.writerow(["№", "Дата", "Имя", "Телефон", "E-mail", "Запрос", "Источник", "Статус", "Заметка", "Диалог"])
    for x in rows:
        created = x.created_at if x.created_at.tzinfo else x.created_at.replace(tzinfo=timezone.utc)
        w.writerow([x.id, created.astimezone(stats._tz()).strftime("%d.%m.%Y %H:%M"), x.name, x.phone, x.email,
                    x.comment, "ИИ" if x.source == "ai" else "Форма", STATUS_RU.get(x.status, x.status), x.note,
                    f"{settings.base_url}/admin/dialogs/{x.conversation_id}" if x.conversation_id else ""])
    data = "\ufeff" + buf.getvalue()           # BOM: Excel сразу откроет кириллицу
    stamp = datetime.now().strftime("%Y-%m-%d")
    return Response(data.encode("utf-8"), media_type="text/csv; charset=utf-8",
                    headers={"Content-Disposition": f'attachment; filename="leads-{stamp}.csv"'})


# ---------- настройки ----------

class AiIn(BaseModel):
    api_key: str | None = None
    chat_model: str | None = Field(default=None, max_length=120)
    embed_model: str | None = Field(default=None, max_length=120)
    threshold: float | None = Field(default=None, ge=0, le=0.95)
    daily_token_budget: int | None = Field(default=None, ge=0, le=100_000_000)
    temperature: float | None = Field(default=None, ge=0, le=1.5)


async def _ai_out(s: AsyncSession) -> dict:
    ai = await ai_config(s)
    raw = await get_setting(s, "ai")
    return {"has_key": bool(ai["api_key"]), "key_mask": mask_key(ai["api_key"]), "key_source": ai["key_source"],
            "chat_model": ai["chat_model"], "embed_model": ai["embed_model"], "threshold": raw.get("threshold") or 0,
            "daily_token_budget": ai["daily_token_budget"], "temperature": ai["temperature"],
            "defaults": {"chat_model": settings.chat_model, "embed_model": settings.embed_model,
                         "daily_token_budget": settings.daily_token_budget}}


@router.get("/settings/ai")
async def ai_get(s: AsyncSession = Depends(get_session)):
    return await _ai_out(s)


@router.put("/settings/ai")
async def ai_put(body: AiIn, s: AsyncSession = Depends(get_session)):
    data = body.model_dump(exclude_none=True)
    if "api_key" in data:
        data["api_key"] = data["api_key"].strip()
    await put_setting(s, "ai", data)
    return await _ai_out(s)


@router.post("/settings/ai/test")
async def ai_test(s: AsyncSession = Depends(get_session)):
    """Проверка ключа: один короткий эмбеддинг (стоит доли копейки)."""
    ai = await ai_config(s)
    client = chat.client_factory(ai["api_key"])
    if client is None:
        raise HTTPException(422, "Ключ Polza AI не указан")
    t0 = time.perf_counter()
    try:
        vecs, usage = await client.embed(["проверка связи"], ai["embed_model"], settings.embed_dimensions)
    except polza.LLMError as exc:
        raise HTTPException(502, f"Polza ответила ошибкой: {exc}") from None
    return {"ok": True, "ms": round((time.perf_counter() - t0) * 1000), "dims": len(vecs[0]),
            "model": ai["embed_model"]}


_models_cache: dict[str, tuple[float, list]] = {}


@router.get("/models")
async def models(kind: str = Query("chat", pattern="^(chat|embedding)$"), s: AsyncSession = Depends(get_session)):
    """Список моделей Polza с ценами (₽ за 1 млн токенов). Работает и без ключа."""
    hit = _models_cache.get(kind)
    if hit and time.time() - hit[0] < 3600:
        return hit[1]
    ai = await ai_config(s)
    client = polza.PolzaClient(ai["api_key"] or "")
    try:
        raw = await client.models(kind)
    except Exception:  # noqa: BLE001
        return []
    out = []
    for m in raw:
        tp = m.get("top_provider") or {}
        pr = tp.get("pricing") or {}
        params = set(tp.get("supported_parameters") or m.get("supported_parameters") or [])
        if kind == "chat" and params and "tools" not in params:
            continue
        out.append({"id": m.get("id"), "name": m.get("name") or m.get("id"),
                    "price_in": pr.get("prompt_per_million"), "price_out": pr.get("completion_per_million"),
                    "context": tp.get("context_length") or m.get("context_length")})
    out.sort(key=lambda x: (x["price_in"] is None, float(x["price_in"] or 0)))
    _models_cache[kind] = (time.time(), out)
    return out


class NotifyIn(BaseModel):
    tg_bot_token: str | None = None
    tg_chat_id: str | None = None
    notify_on_lead: bool | None = None
    notify_on_unanswered: bool | None = None


@router.get("/settings/notify")
async def notify_get(s: AsyncSession = Depends(get_session)):
    cfg = await get_setting(s, "notify")
    return {**cfg, "tg_bot_token": mask_key(cfg.get("tg_bot_token", "")), "has_token": bool(cfg.get("tg_bot_token"))}


@router.put("/settings/notify")
async def notify_put(body: NotifyIn, s: AsyncSession = Depends(get_session)):
    data = body.model_dump(exclude_none=True)
    if "tg_bot_token" in data and "…" in data["tg_bot_token"]:
        data.pop("tg_bot_token")            # пришла маска: токен не меняли
    cfg = await put_setting(s, "notify", data)
    return {**cfg, "tg_bot_token": mask_key(cfg.get("tg_bot_token", "")), "has_token": bool(cfg.get("tg_bot_token"))}


@router.post("/settings/notify/test")
async def notify_test(s: AsyncSession = Depends(get_session)):
    cfg = await get_setting(s, "notify")
    if not (cfg.get("tg_bot_token") and cfg.get("tg_chat_id")):
        raise HTTPException(422, "Укажите токен бота и chat_id")
    ok = await notify.send_telegram(cfg["tg_bot_token"], cfg["tg_chat_id"],
                                    "<b>AskDocs</b>: тестовое сообщение. Заявки из чата будут приходить сюда.")
    if not ok:
        raise HTTPException(502, "Telegram не принял сообщение: проверьте токен, chat_id и что бот добавлен в чат")
    return {"ok": True}


# ---------- демо ----------

@router.post("/demo/reset")
async def demo_reset():
    """Пересоздаёт демо-базу. Ключ Polza и настройки Telegram сохраняются."""
    if not settings.demo_reset:
        raise HTTPException(403, "Сброс демо отключён (DEMO_RESET=0)")
    from .. import seed as seed_mod
    from ..db import session_scope
    from ..models import Setting

    async with session_scope() as s:
        keep = {}
        for k in ("ai", "notify"):
            row = await s.get(Setting, k)
            if row and isinstance(row.value, dict):
                keep[k] = dict(row.value)
    await seed_mod.reset_demo()
    async with session_scope() as s:
        for k, v in keep.items():
            await put_setting(s, k, v)
    return {"ok": True}
