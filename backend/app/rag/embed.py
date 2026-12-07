"""Эмбеддинги: Polza AI (если задан ключ) или локальная модель для демо и тестов.

Локальная модель - это хэширование основ слов и буквенных n-грамм в вектор из 768 чисел.
Она не понимает синонимы так, как нейросеть, но отлично находит фрагменты с теми же словами
в любой форме и не требует ни ключа, ни интернета. Модель записывается в каждый фрагмент:
поиск всегда считает запрос той же моделью, что и базу, а при смене модели админка
предлагает переиндексацию.
"""
from __future__ import annotations

import hashlib

import numpy as np

from ..config import settings
from ..llm.polza import PolzaClient, Usage
from .text import terms

LOCAL_MODEL = "local/hash-768"
_DIM = 768


def _h(s: str) -> tuple[int, float]:
    d = hashlib.blake2b(s.encode(), digest_size=8).digest()
    v = int.from_bytes(d, "little")
    return v % _DIM, (1.0 if (v >> 40) & 1 else -1.0)


def local_vector(text: str) -> np.ndarray:
    vec = np.zeros(_DIM, dtype=np.float32)
    ts = terms(text)
    counts: dict[str, int] = {}
    for t in ts:
        counts[t] = counts.get(t, 0) + 1
    for t, n in counts.items():
        w = 1.0 + np.log(n)
        i, s = _h("w:" + t)
        vec[i] += s * w
        if len(t) >= 5 and not t[0].isdigit():         # n-граммы ловят составные слова и опечатки
            for k in range(len(t) - 3):
                i, s = _h("g:" + t[k:k + 4])
                vec[i] += s * w * 0.35
    for a, b in zip(ts, ts[1:]):                       # пары слов: «профнастил с21», «доставка вологда»
        i, s = _h(f"b:{a}_{b}")
        vec[i] += s * 0.5
    n = np.linalg.norm(vec)
    return vec / n if n else vec


def to_blob(v) -> bytes:
    return np.asarray(v, dtype=np.float32).tobytes()


def from_blob(b: bytes | None) -> np.ndarray | None:
    return np.frombuffer(b, dtype=np.float32) if b else None


def normalize(v) -> np.ndarray:
    a = np.asarray(v, dtype=np.float32)
    n = np.linalg.norm(a)
    return a / n if n else a


async def embed_texts(texts: list[str], client: PolzaClient | None, model: str | None = None) -> tuple[list[np.ndarray], str, Usage]:
    """Возвращает нормированные векторы, имя модели и расход."""
    if client is None or (model or "") == LOCAL_MODEL:
        return [local_vector(t) for t in texts], LOCAL_MODEL, Usage(cost_rub=0.0)
    model = model or settings.embed_model
    vecs, usage = await client.embed(texts, model, settings.embed_dimensions)
    return [normalize(v) for v in vecs], model, usage
