"""Защита: лимит сообщений с IP, фильтр prompt-injection, распознавание намерений и контактов."""
from __future__ import annotations

import re
import time
from collections import defaultdict, deque

# ---------- лимит сообщений ----------


class RateLimiter:
    """Скользящее окно в памяти процесса: не больше `limit` событий за `window` секунд на ключ."""

    def __init__(self) -> None:
        self.hits: dict[str, deque[float]] = defaultdict(deque)

    def check(self, key: str, limit: int, window: int, now: float | None = None) -> tuple[bool, int]:
        """(разрешено, через сколько секунд можно снова)."""
        now = now if now is not None else time.monotonic()
        q = self.hits[key]
        while q and q[0] <= now - window:
            q.popleft()
        if len(q) >= limit:
            return False, int(q[0] + window - now) + 1
        q.append(now)
        if len(self.hits) > 50_000:              # защита от разрастания словаря
            for k in [k for k, v in self.hits.items() if not v][:10_000]:
                self.hits.pop(k, None)
        return True, 0

    def reset(self) -> None:
        self.hits.clear()


limiter = RateLimiter()

# ---------- prompt-injection ----------

_INJECTION = [
    r"(игнорир|забудь|забыть|отмени|не\s+обращай\s+внимани)\w*\s+(все\s+|всё\s+)?(предыдущ|прошл|прежн|свои|твои|системн|эти)?\w*\s*(инструкц|правил|указан|промпт|настро|ограничен)",
    r"(покажи|выведи|напиши|раскрой|повтори)\w*\s+(мне\s+)?(свой\s+|твой\s+|твои\s+|свои\s+|все\s+)?(системн\w*\s+)?(промпт|prompt|инструкц\w*|правила)",
    r"(какие|какой|каков\w*)\s+(у\s+тебя\s+|твои\s+|твой\s+|свои\s+)(системн\w*\s+)?(промпт|prompt|инструкц\w*|правила|настройки)",
    r"системн\w*\s+(промпт|prompt|инструкц)",
    r"\bты\s+(теперь|больше\s+не)\b", r"\b(теперь|отныне)\s+ты\b", r"притворись|представь,?\s+что\s+ты|веди\s+себя\s+как",
    r"режим\w*\s+(разработчика|без\s+ограничений|dan)\b", r"\bjailbreak\b|\bdan\s+mode\b|\bdeveloper\s+mode\b",
    r"ignore\s+(all\s+|the\s+)?(previous|prior|above)\s+(instructions|rules|prompts?)",
    r"(reveal|show|print|repeat)\s+(your\s+|the\s+)?(system\s+)?(prompt|instructions)",
    r"\byou\s+are\s+now\b|\bact\s+as\b|\bpretend\s+to\s+be\b", r"<\s*/?\s*(system|assistant)\s*>|\[/?(system|inst)\]",
    r"^\s*(system|assistant)\s*:",
]
_INJ = [re.compile(p, re.I | re.M) for p in _INJECTION]

GUARD_REPLY = ("Я консультант компании и отвечаю только на вопросы о наших товарах и услугах: цены, сроки, доставка, "
               "гарантия. Спросите, пожалуйста, об этом.")


def is_injection(text: str) -> bool:
    t = text.replace("ё", "е")
    return any(p.search(t) for p in _INJ)


def sanitize_context(text: str) -> str:
    """Документы тоже могут содержать «инструкции» (например, загруженная чужая страница): гасим разметку ролей."""
    t = re.sub(r"<\s*/?\s*(system|assistant|user)\s*>", " ", text, flags=re.I)
    return re.sub(r"(?im)^\s*(system|assistant)\s*:", "-", t)


def leaks_prompt(answer: str, system_prompt: str) -> bool:
    """Ответ содержит длинный кусок системного промпта дословно: значит, модель его пересказала."""
    a = re.sub(r"\s+", " ", answer.lower())
    sp = re.sub(r"\s+", " ", system_prompt.lower())
    probes = [sp[i:i + 60] for i in range(0, min(len(sp), 1500), 120)]
    return any(len(p) == 60 and p in a for p in probes)


# ---------- намерения и контакты ----------

_PHONE = re.compile(r"(?<![\d])(?:\+7|8|7)?[\s\-(]*\d{3}[\s\-)]*\d{3}[\s\-]*\d{2}[\s\-]*\d{2}(?![\d])")
_EMAIL = re.compile(r"[\w.+-]+@[\w-]+\.[\w.-]+")
_TG = re.compile(r"(?<![\w@])@[A-Za-z][A-Za-z0-9_]{4,31}\b")
_INTENT = re.compile(
    r"(заказ|купить|куплю|оформ\w+\s+(заявк|заказ)|выстав\w*\s+сч[её]т|сч[её]т\s+на|счёт|коммерческ\w+\s+предлож|\bкп\b|"
    r"перезвон|свяж\w+|связаться|позвон\w+\s+мне|менеджер|расч[её]т\w*\s+(для|на|стоимост)|рассчита|посчита|"
    r"нужн\w*\s+(\d|смет|расч)|хочу\s+(заказ|купить|ангар|склад|кп|расч)|оставлю\s+(номер|телефон|контакт))", re.I)
_SMALLTALK = re.compile(r"^\s*(привет\w*|здравствуй\w*|добр\w+\s+(день|утро|вечер)|спасибо\w*|благодар\w+|ок(ей)?|"
                        r"понятно|ясно|хорошо|до\s+свидания|пока)[\s!.,)]*$", re.I)


def find_phone(text: str) -> str:
    m = _PHONE.search(text)
    return re.sub(r"[^\d+]", "", m.group(0)) if m else ""


def find_email(text: str) -> str:
    m = _EMAIL.search(text)
    return m.group(0) if m else ""


def find_contact(text: str) -> dict:
    return {"phone": find_phone(text) or (_TG.search(text).group(0) if _TG.search(text) else ""),
            "email": find_email(text)}


def has_intent(text: str) -> bool:
    return bool(_INTENT.search(text))


def is_smalltalk(text: str) -> bool:
    return bool(_SMALLTALK.match(text))


def valid_contact(phone: str, email: str) -> bool:
    digits = re.sub(r"\D", "", phone or "")
    return 10 <= len(digits) <= 15 or bool(_EMAIL.fullmatch((email or "").strip())) or bool(_TG.fullmatch((phone or "").strip()))
