"""Диалог с посетителем: поиск по базе знаний -> ответ модели (или локальный ответ) -> заявки.

Ответ отдаётся потоком событий (SSE):
  meta     {conversation_id}
  delta    {text}                      кусок ответа
  sources  {items: [{source, doc, ...}]}
  action   {action: show_form | lead_created, ...}
  done     {answered, message_id, mode}
  error    {message}
"""
from __future__ import annotations

import asyncio
import hashlib
import logging
import re
from datetime import datetime, time, timedelta, timezone
from typing import AsyncIterator
from zoneinfo import ZoneInfo

from sqlalchemy import func, select

from ..config import settings
from ..db import session_scope
from ..llm import polza
from ..llm.prompt import TOOLS, build_system
from ..models import Bot, Conversation, Message, UsageEvent
from ..rag import search as rag_search
from ..rag.text import terms
from . import guard, leads
from .settings_store import ai_config, bot_config, threshold_for

log = logging.getLogger("askdocs.chat")
UNSURE = re.compile(r"уточн\w*\s+у\s+менеджер", re.I)
PRICE_Q = re.compile(r"сколько|цен|стоим|прайс|руб|₽|почем", re.I)
TIME_Q = re.compile(r"срок|когда|сколько\s+(дней|времени)|быстро|долго", re.I)

# Можно подменить в тестах: функция (api_key) -> клиент с методами embed и chat_stream
client_factory = polza.get_client


def visitor_hash(ip: str) -> str:
    return hashlib.sha256(f"askdocs:{ip}".encode()).hexdigest()[:16]


def day_start_utc() -> datetime:
    tz = ZoneInfo(settings.timezone)
    local = datetime.combine(datetime.now(tz).date(), time.min, tzinfo=tz)
    return local.astimezone(timezone.utc)


async def tokens_today(s) -> int:
    v = await s.scalar(select(func.coalesce(func.sum(UsageEvent.tokens_in + UsageEvent.tokens_out), 0))
                       .where(UsageEvent.created_at >= day_start_utc()))
    return int(v or 0)


def pick_sources(hits: list, limit: int = 2, gap: float = 0.12) -> list[dict]:
    """Под ответом показываем 1-2 самых релевантных документа (близких к лучшему по оценке).
    Для ответа без LLM сюда передаются только фрагменты, строки из которых вошли в ответ (gap=1)."""
    good = [h for h in hits if h.passed]
    if not good:
        return []
    best = good[0].score
    out, seen = [], set()
    for h in good:
        if h.score < best - gap or h.source in seen:
            continue
        seen.add(h.source)
        out.append({"source": h.source, "doc": h.doc_name, "kind": h.kind, "page": h.page_from,
                    "section": h.section, "document_id": h.document_id, "score": round(h.score, 3)})
        if len(out) >= limit:
            break
    return out


PRICE_LINE = re.compile(r"\d[\d\s]*(?:[.,]\d+)?\s*(руб|₽|р\.)", re.I)
_UNIT_HEAD = re.compile(r"(?:Цена|Стоимость)\s*,\s*(₽(?:/[^\s;,]+)?|руб\.?(?:/[^\s;,]+)?)\s*$", re.I)
_TRAIL_NUM = re.compile(r"((?:от|до)\s+)?(\d{1,3}(?:[ \u00a0]\d{3})+|\d+)(?:[.,]\d+)?$")


def _with_units(lines: list[str]) -> list[str]:
    """Строки таблицы из PDF теряют шапку: «Тёплый склад ... от 11 800» превращаем в «... **от 11 800 ₽/м²**»."""
    unit, out = "", []
    for line in lines:
        m = _UNIT_HEAD.search(line)
        if m:
            unit = m.group(1)
            out.append(line)
            continue
        if not line or line.startswith(("•", "Примечание")):
            unit = unit if line else ""
        t = _TRAIL_NUM.search(line)
        if unit and t and not PRICE_LINE.search(line):
            line = f"{line[:t.start()].rstrip()} **{t.group(0)} {unit}**"
        out.append(line)
    return out


def _row_text(line: str) -> str:
    """«Тёплый склад | Каркас, ... | от 11 800» из таблицы PDF -> «Тёплый склад: каркас, ..., от 11 800»."""
    cells = [c.strip() for c in line.split(" | ") if c.strip()]
    if len(cells) < 2:
        return line
    rest = [c[0].lower() + c[1:] if len(c) > 1 and c[0].isupper() and c[1].islower() else c for c in cells[1:]]
    return f"{cells[0]}: " + ", ".join(rest)


def local_answer(query: str, hits: list, focus: str = "", used: list | None = None) -> str:
    """Ответ без LLM: самые подходящие строки из найденных фрагментов (демо-режим и экономный режим).
    focus - текущее сообщение, если query склеен с прошлым вопросом («а в Череповец?»): строки про него важнее."""
    q = set(terms(query))
    fq = set(terms(focus)) & q if focus and focus != query else set()
    wants_price, wants_time = bool(PRICE_Q.search(query)), bool(TIME_Q.search(query))
    good = [h for h in hits if h.passed]
    if not good:
        return ""

    def is_heading(line: str, h) -> bool:
        return line.endswith("?") or line == h.section or (len(line.split()) <= 5 and not re.search(r"\d", line))

    top_hit = good[0]
    if top_hit.text and len(top_hit.text) <= 420:
        # короткий раздел (вопрос из FAQ, абзац условий) отдаём целиком, без заголовка
        body = [x.strip(" -•\t") for x in top_hit.text.split("\n") if x.strip() and not is_heading(x.strip(" -•\t"), top_hit)]
        if body and set(terms(" ".join(body))) & (fq or q):
            if used is not None:
                used.append(top_hit)
            return f"По документу «{top_hit.doc_name}»: " + " ".join(_row_text(x) for x in body)
    scored = []
    for rank, h in enumerate(good[:3]):
        lines = _with_units([x.strip(" -•\t") for x in re.split(r"\n|(?<=[.!?])\s+(?=[А-ЯA-Z])", h.text)])
        for i, line in enumerate(lines):
            if len(line) < 12 or len(line) > 400 or is_heading(line, h):
                continue
            lt = set(terms(line))
            hit = len(q & lt)
            if not hit:
                continue
            sc = hit / (len(q) or 1) - rank * 0.08
            if wants_price and re.search(r"\d[\d\s]*(?:[.,]\d+)?\s*(руб|₽|р\.)", line, re.I):
                sc += 0.35
            if wants_time and re.search(r"\d+\s*(дн|рабоч|недел|час|календ)", line, re.I):
                sc += 0.35
            if fq:
                sc += 0.5 * len(fq & lt) / len(fq)
            scored.append((sc, rank, i, line, h, bool(fq & lt)))
    if not scored:
        return ""
    scored.sort(key=lambda x: -x[0])
    if fq and any(x[5] for x in scored):
        scored = [x for x in scored if x[5]]   # уточнение: строки только про новое, без повтора прошлого ответа
    if wants_price and not wants_time:
        priced = [x for x in scored if PRICE_LINE.search(x[3])]
        if priced:
            scored = priced              # спросили цену: строки без цены только мешают
    top = []
    for sc, rank, i, line, h, _f in scored:
        if line not in [t[3] for t in top] and sc >= scored[0][0] * 0.7:
            top.append((rank, i, line, h))
        if len(top) >= 3:
            break
    top.sort(key=lambda x: (x[0], x[1]))
    if used is not None:
        for t in top:
            if t[3] not in used:
                used.append(t[3])
    top = [(r, i, _row_text(line), h.doc_name) for r, i, line, h in top]
    doc = top[0][3]
    if len(top) == 1:
        return f"По документу «{doc}»: {top[0][2]}"
    head = f"Вот что сказано в документе «{doc}»:" if len({t[3] for t in top}) == 1 else "Вот что нашёл в документах:"
    return head + "\n" + "\n".join(f"- {t[2]}" for t in top)


async def _stream_text(text: str) -> AsyncIterator[str]:
    """Локальный ответ тоже отдаём по кусочкам, чтобы виджет вёл себя одинаково."""
    words = re.split(r"(\s+)", text)
    for i in range(0, len(words), 6):
        yield "".join(words[i:i + 6])
        if settings.background_tasks:
            await asyncio.sleep(0.02)


async def handle_message(bot_id: str, conversation_id: str | None, text: str, ip: str,
                         page_url: str = "") -> AsyncIterator[dict]:
    text = text.strip()[: settings.max_message_chars]
    # ---------- 1. диалог, история, поиск ----------
    async with session_scope() as s:
        bot = await s.get(Bot, bot_id)
        cfg = bot_config(bot)
        ai = await ai_config(s)
        conv = await s.get(Conversation, conversation_id) if conversation_id else None
        if conv is None or conv.bot_id != bot_id:
            conv = Conversation(bot_id=bot_id, visitor=visitor_hash(ip), page_url=page_url[:500],
                                first_question=text[:300])
            s.add(conv)
            await s.flush()
        conv_id = conv.id
        prev = list(await s.scalars(select(Message).where(Message.conversation_id == conv_id)
                                    .order_by(Message.id.desc()).limit(settings.history_messages)))
        prev.reverse()
        user_msg = Message(conversation_id=conv_id, role="user", text=text)
        s.add(user_msg)
        conv.messages_count += 1
        conv.last_at = datetime.now(timezone.utc)
        await s.flush()
        user_msg_id = user_msg.id
        over_budget = await tokens_today(s) >= ai["daily_token_budget"]
        client = None if over_budget else client_factory(ai["api_key"])

        injection = guard.is_injection(text)
        # короткий уточняющий вопрос («а с доставкой?») ищем вместе с предыдущим вопросом
        query = text
        last_user = next((m.text for m in reversed(prev) if m.role == "user"), "")
        if last_user and len(terms(text)) <= 3 and not guard.is_smalltalk(text):
            query = f"{last_user} {text}"
        hits, info = [], {"usage": polza.Usage(cost_rub=0.0), "model": ""}
        if not injection:
            try:
                idx = await rag_search.load_index(s, bot_id)
                thr = threshold_for(ai, idx.main_model)
                hits, info = await rag_search.search(s, bot_id, query, client, settings.top_k, thr)
            except polza.LLMError as exc:
                log.warning("Поиск: эмбеддинг запроса не получен (%s), ищу только по словам", exc)
                idx = await rag_search.load_index(s, bot_id)
                thr = threshold_for(ai, idx.main_model)
                hits, info = await rag_search.search(s, bot_id, query, None, settings.top_k, thr)
        if info["usage"].tokens_in:
            s.add(UsageEvent(bot_id=bot_id, kind="embed", model=info["model"], tokens_in=info["usage"].tokens_in,
                             cost_rub=round(info["usage"].cost_rub or 0, 6)))
        history = [{"role": m.role, "content": m.text} for m in prev if m.text]

    yield {"type": "meta", "conversation_id": conv_id}

    good = [h for h in hits if h.passed]
    best = hits[0].score if hits else 0.0
    contact = guard.find_contact(text)
    intent = guard.has_intent(text) or bool(contact["phone"] or contact["email"]) and bool(history)
    answer, answered, mode = "", True, "llm"
    used_hits: list = []                      # фрагменты, из которых собран ответ без LLM
    actions: list[dict] = []
    usage = polza.Usage()
    sources: list[dict] = []

    # ---------- 2. ответ ----------
    try:
        if injection:
            mode, answer = "guard", guard.GUARD_REPLY
            async for part in _stream_text(answer):
                yield {"type": "delta", "text": part}
        elif guard.is_smalltalk(text):
            mode = "local"
            answer = ("Пожалуйста! Если появятся вопросы, пишите." if re.search(r"спасиб|благодар", text, re.I)
                      else "Здравствуйте! Спросите про цены, сроки, доставку или гарантию, я отвечу по нашим документам.")
            async for part in _stream_text(answer):
                yield {"type": "delta", "text": part}
        elif not good and not intent:
            # ниже порога: не выдумываем, предлагаем связаться с менеджером
            mode, answered = ("local" if client is None else "llm"), False
            answer = cfg["unanswered_text"]
            async for part in _stream_text(answer):
                yield {"type": "delta", "text": part}
            actions.append({"action": "show_form", "reason": "unanswered"})
        elif client is not None:
            mode = "llm"
            system = build_system(cfg["company"], good[:6], cfg.get("extra_prompt", ""))
            messages = [{"role": "system", "content": system}, *history[-settings.history_messages:],
                        {"role": "user", "content": text}]
            tool_calls: list[dict] = []
            async for ev in client.chat_stream(messages, ai["chat_model"], TOOLS, temperature=ai["temperature"]):
                if ev.type == "delta":
                    answer += ev.text
                    yield {"type": "delta", "text": ev.text}
                elif ev.type == "tool_calls":
                    tool_calls = ev.tool_calls
                elif ev.type == "usage":
                    usage = ev.usage or usage
            if guard.leaks_prompt(answer, system):
                answer = guard.GUARD_REPLY
                yield {"type": "replace", "text": answer}
            for tc in tool_calls:
                if tc["name"] == "create_lead":
                    actions.append({"action": "create_lead", **tc["arguments"]})
                elif tc["name"] == "show_contact_form":
                    actions.append({"action": "show_form", "reason": "intent"})
            if UNSURE.search(answer) and not any(a["action"] == "create_lead" for a in actions):
                answered = False
                if not any(a["action"] == "show_form" for a in actions):
                    actions.append({"action": "show_form", "reason": "unanswered"})
            if not answer.strip() and not tool_calls:
                answered, answer = False, cfg["unanswered_text"]
                yield {"type": "delta", "text": answer}
                actions.append({"action": "show_form", "reason": "unanswered"})
        else:
            mode = "budget" if over_budget else "local"
            answer = local_answer(query, hits, text, used_hits) if good else ""
            if intent:
                if contact["phone"] or contact["email"]:
                    actions.append({"action": "create_lead", "phone": contact["phone"], "email": contact["email"],
                                    "comment": last_user or text})
                else:
                    actions.append({"action": "show_form", "reason": "intent"})
                    answer = (answer + "\n\n" if answer else "") + "Оставьте телефон, и менеджер подготовит точный расчёт."
            if not answer:
                answered, answer = False, cfg["unanswered_text"]
                actions.append({"action": "show_form", "reason": "unanswered"})
            if answer:
                async for part in _stream_text(answer):
                    yield {"type": "delta", "text": part}
    except polza.LLMError as exc:
        log.warning("Polza: %s", exc)
        if not answer:
            mode = "local"
            answer = local_answer(query, hits, text, used_hits) if good else ""
            answered = bool(answer)
            if not answer:
                answer = cfg["unanswered_text"]
                actions.append({"action": "show_form", "reason": "unanswered"})
            async for part in _stream_text(answer):
                yield {"type": "delta", "text": part}

    if answered and mode in ("llm", "local", "budget") and good:
        sources = pick_sources(used_hits, gap=1) if mode != "llm" and used_hits else pick_sources(hits)
        if cfg.get("show_sources", True) and sources:
            yield {"type": "sources", "items": sources}

    # ---------- 3. сохранение, заявки, расход ----------
    async with session_scope() as s:
        bot = await s.get(Bot, bot_id)
        conv = await s.get(Conversation, conv_id)
        lead_event = None
        for a in actions:
            if a["action"] != "create_lead":
                continue
            phone, email = (a.get("phone") or contact["phone"] or "").strip(), (a.get("email") or contact["email"] or "").strip()
            if not guard.valid_contact(phone, email):
                actions.append({"action": "show_form", "reason": "intent"})
                continue
            lead = await leads.create_lead(s, bot, conv_id, name=a.get("name", ""), phone=phone, email=email,
                                           comment=a.get("comment") or text, source="ai")
            lead_event = {"action": "lead_created", "lead_id": lead.id}
            if not answer.strip():
                who = f", {lead.name}" if lead.name else ""
                answer = f"Спасибо{who}! Передал заявку менеджеру: он свяжется с вами в рабочее время."
                yield {"type": "delta", "text": answer}
            answered = True
        cost = usage.cost_rub if usage.cost_rub is not None else (
            usage.tokens_in * settings.chat_price_in + usage.tokens_out * settings.chat_price_out) / 1e6
        msg = Message(conversation_id=conv_id, role="assistant", text=answer, sources=sources, answered=answered,
                      score=round(best, 4), mode=mode, tokens_in=usage.tokens_in, tokens_out=usage.tokens_out,
                      cost_rub=round(cost, 6))
        s.add(msg)
        if usage.tokens_in or usage.tokens_out:
            s.add(UsageEvent(bot_id=bot_id, kind="chat", model=ai["chat_model"], tokens_in=usage.tokens_in,
                             tokens_out=usage.tokens_out, cost_rub=round(cost, 6)))
        conv.messages_count += 1
        conv.last_at = datetime.now(timezone.utc)
        if not answered:
            conv.unanswered += 1
        if injection:
            conv.flagged = True
        user_msg = await s.get(Message, user_msg_id)
        user_msg.answered, user_msg.score = answered, round(best, 4)
        await s.flush()
        msg_id = msg.id
        bot_name = bot.name

    if not answered and mode != "guard":
        leads.fire(leads.notify_unanswered(bot_name, text, conv_id))
    if lead_event:
        yield {"type": "action", **lead_event}
    elif any(a["action"] == "show_form" for a in actions):
        reason = next(a.get("reason", "") for a in actions if a["action"] == "show_form")
        yield {"type": "action", "action": "show_form", "reason": reason}
    yield {"type": "done", "answered": answered, "message_id": msg_id, "mode": mode}
