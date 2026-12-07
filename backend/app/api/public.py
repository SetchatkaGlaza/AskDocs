"""Публичное API для виджета: настройки бота, чат (SSE), заявка из формы, история диалога."""
from __future__ import annotations

import json

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, Field
from sqlalchemy.ext.asyncio import AsyncSession

from ..config import settings
from ..db import get_session
from ..models import Bot, Conversation
from ..services import chat, guard, leads
from ..services.settings_store import bot_config
from .deps import check_password, client_ip, make_token

router = APIRouter()


class LoginIn(BaseModel):
    login: str
    password: str


@router.post("/api/auth/login", tags=["auth"])
async def login(body: LoginIn, request: Request):
    ok, wait = guard.limiter.check(f"login:{client_ip(request)}", 10, 300)
    if not ok:
        raise HTTPException(429, f"Слишком много попыток. Подождите {wait} с")
    if not check_password(body.login, body.password):
        raise HTTPException(401, "Неверный логин или пароль")
    return {"token": make_token(body.login), "login": body.login}


async def _bot(s: AsyncSession, bot_id: str) -> Bot:
    bot = await s.get(Bot, bot_id)
    if not bot:
        raise HTTPException(404, "Бот не найден")
    return bot


PUBLIC_FIELDS = ("company", "title", "subtitle", "greeting", "color", "avatar", "position", "launcher_text",
                 "suggestions", "lead_title", "privacy_url", "show_sources")


@router.get("/api/v1/bots/{bot_id}/config", tags=["widget"])
async def widget_config(bot_id: str, s: AsyncSession = Depends(get_session)):
    bot = await _bot(s, bot_id)
    cfg = bot_config(bot)
    return {"id": bot.id, "name": bot.name, **{k: cfg.get(k) for k in PUBLIC_FIELDS}}


class ChatIn(BaseModel):
    message: str = Field(min_length=1, max_length=4000)
    conversation_id: str | None = None
    page_url: str = ""


def sse(ev: dict) -> str:
    return f"event: {ev['type']}\ndata: {json.dumps(ev, ensure_ascii=False)}\n\n"


@router.post("/api/v1/bots/{bot_id}/chat", tags=["widget"])
async def chat_endpoint(bot_id: str, body: ChatIn, request: Request, s: AsyncSession = Depends(get_session)):
    """Ответ потоком Server-Sent Events. Лимит: 20 сообщений за 10 минут с одного IP."""
    await _bot(s, bot_id)
    text = body.message.strip()
    if not text:
        raise HTTPException(422, "Пустое сообщение")
    if len(text) > settings.max_message_chars:
        raise HTTPException(422, f"Сообщение длиннее {settings.max_message_chars} символов")
    ip = client_ip(request)
    ok, wait = guard.limiter.check(f"chat:{ip}", settings.rate_limit_messages, settings.rate_limit_window_sec)
    if not ok:
        raise HTTPException(429, {"message": f"Слишком много сообщений. Попробуйте через {max(1, wait // 60)} мин.",
                                  "retry_after": wait})

    async def gen():
        try:
            async for ev in chat.handle_message(bot_id, body.conversation_id, text, ip, body.page_url):
                yield sse(ev)
        except Exception:  # noqa: BLE001
            chat.log.exception("Ошибка в чате")
            yield sse({"type": "error", "message": "Не получилось ответить. Попробуйте ещё раз или оставьте контакт."})

    return StreamingResponse(gen(), media_type="text/event-stream",
                             headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"})


class LeadIn(BaseModel):
    name: str = Field(default="", max_length=120)
    phone: str = Field(default="", max_length=60)
    email: str = Field(default="", max_length=120)
    comment: str = Field(default="", max_length=2000)
    conversation_id: str | None = None
    website: str = ""        # ловушка для ботов: поле скрыто, человек его не заполнит


@router.post("/api/v1/bots/{bot_id}/leads", tags=["widget"])
async def lead_from_form(bot_id: str, body: LeadIn, request: Request, s: AsyncSession = Depends(get_session)):
    bot = await _bot(s, bot_id)
    ok, wait = guard.limiter.check(f"lead:{client_ip(request)}", 5, 600)
    if not ok:
        raise HTTPException(429, "Слишком много заявок, попробуйте позже")
    if body.website:
        return {"ok": True, "id": 0}
    if not guard.valid_contact(body.phone, body.email):
        raise HTTPException(422, "Укажите телефон, Telegram или e-mail, чтобы менеджер мог ответить")
    conv_id = body.conversation_id
    if conv_id:
        conv = await s.get(Conversation, conv_id)
        if not conv or conv.bot_id != bot.id:
            conv_id = None
    comment = body.comment
    if not comment and conv_id:
        conv = await s.get(Conversation, conv_id)
        comment = conv.first_question if conv else ""
    lead = await leads.create_lead(s, bot, conv_id, name=body.name, phone=body.phone, email=body.email,
                                   comment=comment, source="form")
    return {"ok": True, "id": lead.id}


@router.get("/api/v1/bots/{bot_id}/conversations/{conv_id}", tags=["widget"])
async def conversation_history(bot_id: str, conv_id: str, s: AsyncSession = Depends(get_session)):
    """История для виджета после перезагрузки страницы (id диалога хранится в localStorage посетителя)."""
    from sqlalchemy import select

    from ..models import Message

    conv = await s.get(Conversation, conv_id)
    if not conv or conv.bot_id != bot_id:
        raise HTTPException(404, "Диалог не найден")
    rows = await s.scalars(select(Message).where(Message.conversation_id == conv_id).order_by(Message.id.desc()).limit(30))
    return {"id": conv.id, "has_lead": conv.has_lead,
            "messages": [{"role": m.role, "text": m.text, "sources": m.sources or [], "answered": m.answered}
                         for m in reversed(list(rows))]}
