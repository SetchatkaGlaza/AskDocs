"""Гибридный поиск: векторная близость + полнотекстовый BM25 по основам слов.

1. Векторный поиск: косинус между запросом и фрагментами, берём top-K.
2. Полнотекстовый: BM25 по основам слов (стемминг), тоже top-K. Ловит артикулы, марки
   и числа («С21», «HC35-1000»), которые эмбеддинги часто «размывают».
3. Кандидаты объединяются, итоговая оценка = 0,6 x косинус + 0,4 x BM25 (нормирован в 0..1).
4. Порог отсекает слабые совпадения: если выше порога ничего нет, бот не выдумывает,
   а говорит «Уточню у менеджера» и записывает вопрос в «без ответа».

Индекс бота держится в памяти (numpy-матрица), пересобирается при изменении базы знаний.
Для десятков тысяч фрагментов этого достаточно; дальше можно подключить pgvector (см. docs/ARCHITECTURE.md).
"""
from __future__ import annotations

import math
from collections import Counter
from dataclasses import dataclass, field

import numpy as np
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from ..llm.polza import PolzaClient, Usage
from ..models import Chunk, Document
from .embed import LOCAL_MODEL, embed_texts, from_blob
from .text import terms

W_VEC, W_FTS = 0.6, 0.4
K1, B = 1.4, 0.75
STRICT_FTS, STRICT_VEC = 0.5, 0.45
HEAD_BONUS = 0.06

_versions: dict[str, int] = {}
_cache: dict[str, BotIndex] = {}


def invalidate(bot_id: str) -> None:
    _versions[bot_id] = _versions.get(bot_id, 0) + 1


@dataclass
class Hit:
    chunk_id: int
    document_id: int
    doc_name: str
    kind: str
    section: str
    page_from: int | None
    page_to: int | None
    text: str
    vector: float
    fts: float
    score: float
    passed: bool = False

    @property
    def source(self) -> str:
        return source_label(self.doc_name, self.kind, self.page_from, self.page_to, self.section)

    def as_dict(self) -> dict:
        return {"chunk_id": self.chunk_id, "document_id": self.document_id, "doc": self.doc_name, "kind": self.kind,
                "section": self.section, "page_from": self.page_from, "page_to": self.page_to,
                "source": self.source, "text": self.text, "vector": round(self.vector, 4),
                "fts": round(self.fts, 4), "score": round(self.score, 4), "passed": self.passed}


def source_label(doc: str, kind: str, p1: int | None, p2: int | None, section: str) -> str:
    parts = [doc]
    if p1:
        parts.append(f"стр. {p1}" if not p2 or p2 == p1 else f"стр. {p1}-{p2}")
    elif section:
        parts.append(section if section.startswith("лист") else f"раздел «{section}»")
    return ", ".join(parts)


@dataclass
class BotIndex:
    version: int
    ids: list[int]
    meta: list[tuple]                       # (document_id, doc_name, kind, section, page_from, page_to, text)
    models: list[str]
    matrices: dict[str, tuple[np.ndarray, np.ndarray]] = field(default_factory=dict)   # модель -> (позиции, матрица)
    postings: dict[str, list[tuple[int, int]]] = field(default_factory=dict)
    lengths: np.ndarray | None = None
    heads: list[set[str]] = field(default_factory=list)          # основы слов заголовка раздела или листа
    avgdl: float = 1.0

    @property
    def size(self) -> int:
        return len(self.ids)

    @property
    def main_model(self) -> str:
        if not self.models:
            return ""
        return Counter(self.models).most_common(1)[0][0]

    def idf(self, t: str) -> float:
        n = len(self.postings.get(t, ()))
        return math.log(1 + (self.size - n + 0.5) / (n + 0.5))


async def load_index(s: AsyncSession, bot_id: str) -> BotIndex:
    ver = _versions.setdefault(bot_id, 0)
    cached = _cache.get(bot_id)
    if cached and cached.version == ver:
        return cached
    rows = (await s.execute(
        select(Chunk.id, Chunk.document_id, Document.name, Document.kind, Chunk.section, Chunk.page_from,
               Chunk.page_to, Chunk.text, Chunk.terms, Chunk.embedding, Chunk.embed_model)
        .join(Document, Document.id == Chunk.document_id)
        .where(Chunk.bot_id == bot_id, Document.status == "ready")
        .order_by(Chunk.document_id, Chunk.ord))).all()
    idx = BotIndex(version=ver, ids=[r[0] for r in rows], meta=[tuple(r[1:8]) for r in rows],
                   models=[r[10] for r in rows], heads=[set(terms(r[4] or "")) for r in rows])
    by_model: dict[str, tuple[list[int], list[np.ndarray]]] = {}
    lengths = []
    for pos, r in enumerate(rows):
        v = from_blob(r[9])
        if v is not None:
            p, m = by_model.setdefault(r[10], ([], []))
            p.append(pos)
            m.append(v)
        tc = Counter((r[8] or "").split())
        lengths.append(sum(tc.values()))
        for t, n in tc.items():
            idx.postings.setdefault(t, []).append((pos, n))
    for model, (p, m) in by_model.items():
        dims = {len(x) for x in m}
        if len(dims) == 1:
            idx.matrices[model] = (np.array(p), np.vstack(m))
    idx.lengths = np.array(lengths, dtype=np.float32) if lengths else np.zeros(0, dtype=np.float32)
    idx.avgdl = float(idx.lengths.mean()) if lengths else 1.0
    _cache[bot_id] = idx
    return idx


def bm25(idx: BotIndex, q_terms: list[str]) -> np.ndarray:
    """Полнотекстовая оценка 0..1: 75% - какая доля «веса» слов запроса (по IDF) есть во фрагменте,
    25% - классический BM25, поделённый на типичный максимум (учитывает частоту слова и длину фрагмента).
    1,0 = все слова запроса есть во фрагменте, причём не мимоходом."""
    scores = np.zeros(idx.size, dtype=np.float32)
    cover = np.zeros(idx.size, dtype=np.float32)
    uniq = list(dict.fromkeys(q_terms))
    if not uniq or not idx.size:
        return scores
    best = total = 0.0
    for t in uniq:
        idf = idx.idf(t)
        total += idf
        best += idf * (K1 + 1) / (1 + K1 * (1 - B + B * 0.6))     # «хорошее» совпадение: слово встречается ~1 раз
        for pos, tf in idx.postings.get(t, ()):
            dl = idx.lengths[pos]
            scores[pos] += idf * tf * (K1 + 1) / (tf + K1 * (1 - B + B * dl / idx.avgdl))
            cover[pos] += idf
    if best <= 0 or total <= 0:
        return scores
    return np.clip(0.75 * cover / total + 0.25 * np.clip(scores / best, 0, 1), 0, 1)


async def search(s: AsyncSession, bot_id: str, query: str, client: PolzaClient | None, k: int = 8,
                 threshold: float = 0.3) -> tuple[list[Hit], dict]:
    """Возвращает до k фрагментов, отсортированных по итоговой оценке, и сведения о поиске."""
    idx = await load_index(s, bot_id)
    info = {"chunks": idx.size, "model": idx.main_model, "mode": "hybrid", "usage": Usage(cost_rub=0.0),
            "threshold": threshold}
    if not idx.size or not query.strip():
        return [], info
    vec_scores = np.zeros(idx.size, dtype=np.float32)
    model = idx.main_model
    if model in idx.matrices and (client is not None or model == LOCAL_MODEL):
        (qv,), _, usage = await embed_texts([query], client, model)
        info["usage"] = usage
        pos, mat = idx.matrices[model]
        if mat.shape[1] == len(qv):
            vec_scores[pos] = np.clip(mat @ qv, 0, 1)
    else:
        info["mode"] = "fts"         # фрагменты посчитаны моделью Polza, а ключа сейчас нет
    fts = bm25(idx, terms(query))
    w_vec, w_fts = (W_VEC, W_FTS) if info["mode"] == "hybrid" else (0.0, 1.0)
    # без нейросетевых эмбеддингов (локальная модель или только BM25) нет LLM, которая отсеет «почти подходящее»,
    # поэтому требуем ещё и совпадения большей части слов запроса
    strict = model == LOCAL_MODEL or info["mode"] == "fts"
    info["strict"] = strict
    cand = set(np.argsort(-vec_scores)[:k].tolist()) | set(np.argsort(-fts)[:k].tolist())
    hits = []
    q_set = set(terms(query))
    for pos in cand:
        sc = w_vec * float(vec_scores[pos]) + w_fts * float(fts[pos])
        if q_set and idx.heads[pos] & q_set:
            # слова запроса есть в заголовке раздела или листа: «Гарантия», «Наличие на складе»
            sc = min(1.0, sc + HEAD_BONUS * len(idx.heads[pos] & q_set) / len(q_set))
        if sc <= 0:
            continue
        d_id, name, kind, section, p1, p2, text = idx.meta[pos]
        hits.append(Hit(idx.ids[pos], d_id, name, kind, section, p1, p2, text,
                        float(vec_scores[pos]), float(fts[pos]), sc,
                        bool(sc >= threshold and (not strict or fts[pos] >= STRICT_FTS or vec_scores[pos] >= STRICT_VEC))))
    hits.sort(key=lambda h: -h.score)
    return hits[:k], info
