"""Настройки, которые меняются в админке: ИИ (ключ Polza, модели, порог, бюджет) и уведомления."""
from __future__ import annotations

from copy import deepcopy

from sqlalchemy.ext.asyncio import AsyncSession

from ..config import settings
from ..models import Bot, Setting

DEFAULTS: dict[str, dict] = {
    "ai": {
        "api_key": "",               # если пусто, берётся POLZA_API_KEY из .env
        "chat_model": "",
        "embed_model": "",
        "threshold": 0.0,            # 0 = автоматически по модели эмбеддингов
        "daily_token_budget": 0,     # 0 = из .env
        "temperature": 0.2,
    },
    "notify": {
        "tg_bot_token": "",
        "tg_chat_id": "",
        "notify_on_lead": True,
        "notify_on_unanswered": False,
    },
}

BOT_DEFAULTS: dict = {
    "company": "ПромКаркас",
    "title": "Консультант",
    "subtitle": "Отвечу по прайсу, доставке и гарантии",
    "greeting": "Здравствуйте! Я онлайн-консультант. Подскажу цены, сроки и условия по нашим документам. Что вас интересует?",
    "color": "#f97316",
    "avatar": "",                 # data:image/... или URL; пусто = буква на цветном фоне
    "position": "right",
    "launcher_text": "Задать вопрос",
    "suggestions": [],
    "unanswered_text": "Уточню у менеджера: в моих документах нет точного ответа на этот вопрос. Оставьте телефон, и менеджер ответит в течение рабочего дня.",
    "lead_title": "Оставьте контакт - менеджер ответит",
    "privacy_url": "",
    "extra_prompt": "",
    "show_sources": True,
}

# Подобрано на демо-базе: ниже порога фрагменты почти всегда не про то
AUTO_THRESHOLDS = {"local/hash-768": 0.22, "default": 0.30}


async def get_setting(s: AsyncSession, key: str) -> dict:
    row = await s.get(Setting, key)
    data = deepcopy(DEFAULTS.get(key, {}))
    if row and isinstance(row.value, dict):
        data.update(row.value)
    if key == "notify":
        data["tg_bot_token"] = data.get("tg_bot_token") or settings.tg_bot_token
        data["tg_chat_id"] = data.get("tg_chat_id") or settings.tg_chat_id
    return data


async def put_setting(s: AsyncSession, key: str, value: dict) -> dict:
    allowed = set(DEFAULTS.get(key, {}).keys())
    clean = {k: v for k, v in value.items() if k in allowed}
    row = await s.get(Setting, key)
    if row:
        row.value = {**(row.value or {}), **clean}
    else:
        s.add(Setting(key=key, value=clean))
    await s.flush()
    return await get_setting(s, key)


async def ai_config(s: AsyncSession) -> dict:
    """Итоговые параметры ИИ: значения из админки поверх .env."""
    a = await get_setting(s, "ai")
    key = (a.get("api_key") or settings.polza_api_key or "").strip()
    return {
        "api_key": key,
        "key_source": "admin" if a.get("api_key") else ("env" if settings.polza_api_key else ""),
        "chat_model": a.get("chat_model") or settings.chat_model,
        "embed_model": a.get("embed_model") or settings.embed_model,
        "threshold": float(a.get("threshold") or 0),
        "daily_token_budget": int(a.get("daily_token_budget") or settings.daily_token_budget),
        "temperature": float(a.get("temperature") if a.get("temperature") is not None else 0.2),
    }


def threshold_for(ai: dict, embed_model: str) -> float:
    if ai.get("threshold"):
        return float(ai["threshold"])
    return AUTO_THRESHOLDS.get(embed_model, AUTO_THRESHOLDS["default"])


def bot_config(bot: Bot) -> dict:
    return {**deepcopy(BOT_DEFAULTS), **(bot.config or {})}


def mask_key(k: str) -> str:
    return f"{k[:6]}…{k[-4:]}" if len(k) > 12 else ("•" * len(k) if k else "")
