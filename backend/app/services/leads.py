"""Заявки из чата: форма в виджете или вызов функции create_lead моделью. Дублируются в Telegram."""
from __future__ import annotations

import asyncio
import logging

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from ..config import settings
from ..db import session_scope
from ..models import Bot, Conversation, Lead, Message
from . import notify
from .settings_store import get_setting

log = logging.getLogger("askdocs.leads")
_tasks: set[asyncio.Task] = set()


async def create_lead(s: AsyncSession, bot: Bot, conversation_id: str | None, *, name: str = "", phone: str = "",
                      email: str = "", comment: str = "", source: str = "form") -> Lead:
    lead = Lead(bot_id=bot.id, conversation_id=conversation_id, name=name.strip()[:120], phone=phone.strip()[:60],
                email=email.strip()[:120], comment=comment.strip()[:2000], source=source)
    s.add(lead)
    if conversation_id:
        conv = await s.get(Conversation, conversation_id)
        if conv:
            conv.has_lead = True
    await s.flush()
    if settings.background_tasks:
        t = asyncio.create_task(notify_lead(lead.id))
        _tasks.add(t)
        t.add_done_callback(_tasks.discard)
    return lead


async def notify_lead(lead_id: int) -> bool:
    async with session_scope() as s:
        lead = await s.get(Lead, lead_id)
        if not lead:
            return False
        cfg = await get_setting(s, "notify")
        if not (cfg.get("notify_on_lead") and cfg.get("tg_bot_token") and cfg.get("tg_chat_id")):
            return False
        bot = await s.get(Bot, lead.bot_id)
        dialog = []
        if lead.conversation_id:
            rows = await s.scalars(select(Message).where(Message.conversation_id == lead.conversation_id)
                                   .order_by(Message.id.desc()).limit(6))
            dialog = [{"role": m.role, "text": m.text} for m in reversed(list(rows))]
        text = notify.lead_text({"id": lead.id, "bot": bot.name if bot else lead.bot_id, "name": lead.name,
                                 "phone": lead.phone, "email": lead.email, "comment": lead.comment,
                                 "source": lead.source, "dialog": dialog,
                                 "admin_url": f"{settings.base_url}/admin/leads?id={lead.id}"})
        token, chat = cfg["tg_bot_token"], cfg["tg_chat_id"]
    ok = await notify.send_telegram(token, chat, text)
    if ok:
        async with session_scope() as s:
            lead = await s.get(Lead, lead_id)
            if lead:
                lead.tg_sent = True
    return ok


async def notify_unanswered(bot_name: str, question: str, conversation_id: str) -> None:
    async with session_scope() as s:
        cfg = await get_setting(s, "notify")
    if cfg.get("notify_on_unanswered") and cfg.get("tg_bot_token") and cfg.get("tg_chat_id"):
        await notify.send_telegram(cfg["tg_bot_token"], cfg["tg_chat_id"],
                                   notify.unanswered_text(bot_name, question,
                                                          f"{settings.base_url}/admin/dialogs/{conversation_id}"))


def fire(coro) -> None:
    if not settings.background_tasks:
        coro.close()
        return
    t = asyncio.create_task(coro)
    _tasks.add(t)
    t.add_done_callback(_tasks.discard)
