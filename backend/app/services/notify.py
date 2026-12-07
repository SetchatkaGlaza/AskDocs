"""Уведомления менеджеру в Telegram (Bot API): новая заявка из чата и, по желанию, вопросы без ответа.

Отправка идёт в фоне и никогда не мешает посетителю: ошибки только логируются.
"""
from __future__ import annotations

import html
import logging

import httpx

log = logging.getLogger("askdocs.notify")
TG_API = "https://api.telegram.org"


def lead_text(info: dict) -> str:
    e = html.escape
    lines = [f"<b>Новая заявка из чата #{info['id']}</b>", f"Бот: {e(info['bot'])}"]
    if info.get("name"):
        lines.append(f"Имя: {e(info['name'])}")
    if info.get("phone"):
        lines.append(f"Телефон: {e(info['phone'])}")
    if info.get("email"):
        lines.append(f"E-mail: {e(info['email'])}")
    if info.get("comment"):
        lines.append(f"Запрос: {e(info['comment'][:400])}")
    lines.append("Источник: " + ("ИИ распознал намерение" if info.get("source") == "ai" else "форма в чате"))
    if info.get("dialog"):
        lines += ["", "<b>Последние сообщения:</b>"]
        for m in info["dialog"][-6:]:
            who = "Клиент" if m["role"] == "user" else "Бот"
            lines.append(f"{who}: {e(m['text'][:220])}")
    if info.get("admin_url"):
        lines += ["", f"Диалог: {e(info['admin_url'])}"]
    return "\n".join(lines)


def unanswered_text(bot: str, question: str, admin_url: str = "") -> str:
    e = html.escape
    t = f"<b>Вопрос без ответа</b>\nБот: {e(bot)}\n«{e(question[:500])}»\n\nДобавьте ответ в базу знаний, чтобы бот отвечал сам."
    return t + (f"\n{e(admin_url)}" if admin_url else "")


async def send_telegram(token: str, chat_id: str, text: str, client: httpx.AsyncClient | None = None) -> bool:
    own = client is None
    client = client or httpx.AsyncClient(timeout=20)
    try:
        r = await client.post(f"{TG_API}/bot{token}/sendMessage",
                              json={"chat_id": chat_id, "text": text, "parse_mode": "HTML",
                                    "disable_web_page_preview": True})
        ok = r.status_code == 200 and r.json().get("ok")
        if not ok:
            log.warning("Telegram ответил %s: %s", r.status_code, r.text[:300])
        return bool(ok)
    except Exception as exc:  # noqa: BLE001
        log.warning("Не удалось отправить в Telegram: %s", exc)
        return False
    finally:
        if own:
            await client.aclose()
