"""Сводка для админки: диалоги, доля ответов, заявки, расход токенов и денег по дням.

Группировка по дням идёт в Python по часовому поясу из настроек: так одинаково работает
и на SQLite, и на PostgreSQL. Выбираются только нужные колонки за выбранный период.
"""
from __future__ import annotations

from collections import Counter, defaultdict
from datetime import date, datetime, timedelta, timezone
from zoneinfo import ZoneInfo

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from ..config import settings
from ..models import Conversation, Document, Lead, Message, UsageEvent


def _tz():
    return ZoneInfo(settings.timezone)


def _day(dt: datetime) -> date:
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(_tz()).date()


def _range(days: int) -> tuple[list[date], datetime]:
    today = datetime.now(_tz()).date()
    ds = [today - timedelta(days=i) for i in range(days - 1, -1, -1)]
    start = datetime.combine(ds[0], datetime.min.time(), tzinfo=_tz()).astimezone(timezone.utc)
    return ds, start


async def overview(s: AsyncSession, bot_id: str | None, days: int = 30) -> dict:
    ds, start = _range(days)
    prev_start = start - timedelta(days=days)

    def flt(q, col_bot):
        return q.where(col_bot == bot_id) if bot_id else q

    convs = (await s.execute(flt(select(Conversation.started_at, Conversation.unanswered, Conversation.has_lead,
                                        Conversation.messages_count)
                                 .where(Conversation.started_at >= prev_start), Conversation.bot_id))).all()
    q_rows = (await s.execute(flt(select(Message.created_at, Message.answered)
                                  .join(Conversation, Conversation.id == Message.conversation_id)
                                  .where(Message.role == "user", Message.created_at >= prev_start),
                                  Conversation.bot_id))).all()
    lead_rows = (await s.execute(flt(select(Lead.created_at, Lead.status, Lead.source)
                                     .where(Lead.created_at >= prev_start), Lead.bot_id))).all()
    use_rows = (await s.execute(flt(select(UsageEvent.created_at, UsageEvent.cost_rub,
                                           UsageEvent.tokens_in + UsageEvent.tokens_out)
                                    .where(UsageEvent.created_at >= prev_start), UsageEvent.bot_id))).all()

    def split(rows, idx=0):
        cur = [r for r in rows if r[idx].replace(tzinfo=r[idx].tzinfo or timezone.utc) >= start]
        prev = [r for r in rows if r[idx].replace(tzinfo=r[idx].tzinfo or timezone.utc) < start]
        return cur, prev

    c_cur, c_prev = split(convs)
    q_cur, q_prev = split(q_rows)
    l_cur, l_prev = split(lead_rows)
    u_cur, u_prev = split(use_rows)

    def rate(qs):
        return round(100 * sum(1 for r in qs if r[1]) / len(qs), 1) if qs else 0.0

    def conv_rate(cs):
        return round(100 * sum(1 for r in cs if r[2]) / len(cs), 1) if cs else 0.0

    series = {d: {"date": d.isoformat(), "dialogs": 0, "questions": 0, "unanswered": 0, "leads": 0, "cost": 0.0}
              for d in ds}
    for r in c_cur:
        series[_day(r[0])]["dialogs"] += 1
    for r in q_cur:
        x = series[_day(r[0])]
        x["questions"] += 1
        x["unanswered"] += 0 if r[1] else 1
    for r in l_cur:
        series[_day(r[0])]["leads"] += 1
    for r in u_cur:
        series[_day(r[0])]["cost"] += r[1] or 0

    kpi = {
        "dialogs": len(c_cur), "dialogs_prev": len(c_prev),
        "questions": len(q_cur), "questions_prev": len(q_prev),
        "answer_rate": rate(q_cur), "answer_rate_prev": rate(q_prev),
        "leads": len(l_cur), "leads_prev": len(l_prev),
        "conversion": conv_rate(c_cur), "conversion_prev": conv_rate(c_prev),
        "cost": round(sum(r[1] or 0 for r in u_cur), 2), "cost_prev": round(sum(r[1] or 0 for r in u_prev), 2),
        "tokens": int(sum(r[2] or 0 for r in u_cur)),
    }
    kpi["cost_per_lead"] = round(kpi["cost"] / kpi["leads"], 2) if kpi["leads"] else 0
    for x in series.values():
        x["cost"] = round(x["cost"], 2)

    # частые вопросы без ответа: что добавить в базу знаний
    un = (await s.execute(flt(select(Message.text, Message.created_at, Message.conversation_id)
                              .join(Conversation, Conversation.id == Message.conversation_id)
                              .where(Message.role == "user", Message.answered.is_(False), Message.created_at >= start)
                              .order_by(Message.id.desc()).limit(400), Conversation.bot_id))).all()
    groups: dict[str, dict] = {}
    for text, at, cid in un:
        key = " ".join(text.lower().split())[:80]
        g = groups.setdefault(key, {"text": text, "count": 0, "last_at": at.isoformat(), "conversation_id": cid})
        g["count"] += 1
    top_unanswered = sorted(groups.values(), key=lambda g: (g["count"], g["last_at"]), reverse=True)[:6]

    docs = (await s.execute(flt(select(Document.status, func.count(), func.coalesce(func.sum(Document.chunks_count), 0))
                                .group_by(Document.status), Document.bot_id))).all()
    kb = {"documents": sum(r[1] for r in docs), "chunks": int(sum(r[2] for r in docs)),
          "by_status": {r[0]: r[1] for r in docs}}
    sources = Counter(r[2] for r in l_cur)
    return {"kpi": kpi, "series": list(series.values()), "top_unanswered": top_unanswered, "kb": kb,
            "lead_sources": {"form": sources.get("form", 0), "ai": sources.get("ai", 0)}}


async def usage(s: AsyncSession, bot_id: str | None, days: int = 30) -> dict:
    ds, start = _range(days)
    q = select(UsageEvent.created_at, UsageEvent.kind, UsageEvent.model, UsageEvent.tokens_in, UsageEvent.tokens_out,
               UsageEvent.cost_rub).where(UsageEvent.created_at >= start)
    if bot_id:
        q = q.where(UsageEvent.bot_id == bot_id)
    rows = (await s.execute(q)).all()
    series = {d: {"date": d.isoformat(), "chat_in": 0, "chat_out": 0, "embed": 0, "cost_chat": 0.0, "cost_embed": 0.0,
                  "requests": 0} for d in ds}
    models: dict[tuple[str, str], dict] = defaultdict(lambda: {"requests": 0, "tokens_in": 0, "tokens_out": 0, "cost": 0.0})
    for at, kind, model, tin, tout, cost in rows:
        x = series[_day(at)]
        if kind == "chat":
            x["chat_in"] += tin
            x["chat_out"] += tout
            x["cost_chat"] += cost or 0
            x["requests"] += 1
        else:
            x["embed"] += tin
            x["cost_embed"] += cost or 0
        m = models[(kind, model)]
        m["requests"] += 1
        m["tokens_in"] += tin
        m["tokens_out"] += tout
        m["cost"] += cost or 0
    for x in series.values():
        x["cost_chat"], x["cost_embed"] = round(x["cost_chat"], 3), round(x["cost_embed"], 3)
        x["cost"] = round(x["cost_chat"] + x["cost_embed"], 3)
    total_cost = sum(x["cost"] for x in series.values())
    chats = sum(x["requests"] for x in series.values())
    today = series[ds[-1]]
    return {
        "series": list(series.values()),
        "models": sorted([{"kind": k, "model": m, **{kk: (round(vv, 3) if kk == "cost" else vv) for kk, vv in v.items()}}
                          for (k, m), v in models.items()], key=lambda r: -r["cost"]),
        "totals": {"cost": round(total_cost, 2), "requests": chats,
                   "tokens": sum(x["chat_in"] + x["chat_out"] + x["embed"] for x in series.values()),
                   "avg_cost": round(total_cost / chats, 3) if chats else 0,
                   "month_forecast": round(total_cost / days * 30, 2)},
        "today": {"tokens": today["chat_in"] + today["chat_out"] + today["embed"], "cost": today["cost"]},
    }
