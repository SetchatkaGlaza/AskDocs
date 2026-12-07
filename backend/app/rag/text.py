"""Работа с текстом: оценка токенов, основы слов (стемминг) и нарезка на фрагменты.

Токены считаем приближённо и без внешних словарей: слово кириллицей в BPE-токенизаторах
современных моделей занимает примерно один токен на 3-4 буквы, латиница и цифры плотнее.
Погрешность в пределах 10-15 % для оценки размера фрагмента вполне достаточна.
"""
from __future__ import annotations

import hashlib
import math
import re
from dataclasses import dataclass, field

import snowballstemmer

_WORD = re.compile(r"[A-Za-zА-Яа-яЁё]+|\d+(?:[.,]\d+)?|[^\sA-Za-zА-Яа-яЁё\d]")
_TERM = re.compile(r"[a-zа-яё0-9]+(?:[.,][0-9]+)?", re.I)
_CYR = re.compile(r"[А-Яа-яЁё]")
_SENT = re.compile(r"(?<=[.!?…;])\s+(?=[«\"(A-ZА-ЯЁ0-9—–-])")

_ru = snowballstemmer.stemmer("russian")
_en = snowballstemmer.stemmer("english")

STOP = set("""
и в во не что он на я с со как а то все она так его но да ты к у же вы за бы по только ее мне было вот от меня
еще нет о из ему теперь когда даже ну вдруг ли если уже или ни быть был него до вас нибудь опять уж вам ведь там
потом себя ничего ей может они тут где есть надо ней для мы тебя их чем была сам чтоб без будто чего раз тоже себе
под будет ж тогда кто этот того потому этого какой совсем ним здесь этом один почти мой тем чтобы нее сейчас были
куда зачем всех никогда можно при наконец два об другой хоть после над больше тот через эти нас про всего них какая
много разве три эту моя впрочем хорошо свою этой перед иногда лучше чуть том нельзя такой им более всегда конечно
всю между это вас ваш ваши мной есть ли подскажите скажите пожалуйста здравствуйте добрый день можно какие какой
какая каких сколько стоит стоят стоимость нужен нужна нужно нужны хочу хотим мне у вас есть ли
ждать ждём ждем долго придётся придется займёт займет the a an of to and or is are in on for with what how
""".split())


def count_tokens(text: str) -> int:
    n = 0
    for w in _WORD.findall(text):
        if len(w) == 1 and not w.isalnum():
            n += 1
        elif _CYR.search(w):
            n += max(1, math.ceil(len(w) / 3.6))
        else:
            n += max(1, math.ceil(len(w) / 4.5))
    return n


def stem(word: str) -> str:
    w = word.lower().replace("ё", "е")
    if w[0].isdigit():
        return w.replace(",", ".")
    if _CYR.search(w):
        return _ru.stemWord(w)
    return _en.stemWord(w)


# составные слова: «металлокаркас» должен находиться и по слову «каркас»
_PREFIXES = ("металло", "электро", "тепло", "гидро", "пароизоляц", "профи", "авто", "энерго", "водо", "пожаро")


def terms(text: str, keep_stop: bool = False) -> list[str]:
    """Основы значимых слов: «профнастила» и «профнастил» дают одну и ту же основу."""
    out = []
    for m in _TERM.findall(text):
        w = m.lower().replace("ё", "е")
        if not keep_stop and (w in STOP or (len(w) < 2 and not w.isdigit())):
            continue
        out.append(stem(w))
        for p in _PREFIXES:
            if w.startswith(p) and len(w) - len(p) >= 5:
                out.append(stem(w[len(p):]))
                break
    return out


def text_hash(text: str) -> str:
    return hashlib.sha1(re.sub(r"\s+", " ", text).strip().encode()).hexdigest()


def clean(text: str) -> str:
    text = text.replace("\u00ad", "").replace("\xa0", " ")
    text = re.sub(r"[ \t]+", " ", text)
    text = re.sub(r" *\n *", "\n", text)
    text = re.sub(r"\n{3,}", "\n\n", text)
    return text.strip()


@dataclass
class Block:
    """Кусок исходного документа с меткой места: страница PDF, лист таблицы или раздел."""
    text: str
    page: int | None = None
    section: str = ""


@dataclass
class Piece:
    text: str
    page_from: int | None
    page_to: int | None
    section: str
    tokens: int
    meta: dict = field(default_factory=dict)


def _units(block: Block, limit: int) -> list[str]:
    """Абзацы, а слишком длинные абзацы режем по предложениям, затем по словам."""
    out: list[str] = []
    for para in re.split(r"\n\s*\n|\n(?=[-•*\d]+[.)]?\s)", block.text):
        para = para.strip()
        if not para:
            continue
        if count_tokens(para) <= limit:
            out.append(para)
            continue
        for sent in _SENT.split(para):
            sent = sent.strip()
            if not sent:
                continue
            if count_tokens(sent) <= limit:
                out.append(sent)
                continue
            words, cur = sent.split(), []
            for w in words:
                cur.append(w)
                if count_tokens(" ".join(cur)) >= limit:
                    out.append(" ".join(cur))
                    cur = []
            if cur:
                out.append(" ".join(cur))
    return out


def chunk_blocks(blocks: list[Block], max_tokens: int = 800, overlap: int = 120) -> list[Piece]:
    """Склеивает абзацы во фрагменты до max_tokens; соседние фрагменты перекрываются на ~overlap токенов.

    Фрагмент не пересекает границу раздела или листа (иначе ссылка на источник будет неточной),
    но может занимать несколько страниц PDF: тогда в источнике будет «стр. 2-3».
    """
    pieces: list[Piece] = []
    cur: list[tuple[str, int | None, int]] = []      # (текст, страница, токены)
    cur_section = None

    def flush(keep_overlap: bool) -> None:
        nonlocal cur
        if not cur:
            return
        text = "\n".join(t for t, _, _ in cur).strip()
        pages = [p for _, p, _ in cur if p is not None]
        pieces.append(Piece(text=text, page_from=min(pages) if pages else None, page_to=max(pages) if pages else None,
                            section=cur_section or "", tokens=count_tokens(text)))
        if not keep_overlap or overlap <= 0:
            cur = []
            return
        tail, n = [], 0
        for item in reversed(cur):
            if n + item[2] > overlap and tail:
                break
            if item[2] > overlap:          # абзац длиннее перекрытия: берём его конец по словам
                words = item[0].split()
                part: list[str] = []
                while words and count_tokens(" ".join([words[-1], *part])) <= overlap:
                    part.insert(0, words.pop())
                if part:
                    tail.insert(0, (" ".join(part), item[1], count_tokens(" ".join(part))))
                break
            tail.insert(0, item)
            n += item[2]
        cur = tail if len(tail) < len(cur) else []

    cur_page = None
    for block in blocks:
        # граница раздела, листа или страницы PDF: начинаем новый фрагмент, чтобы источник был точным
        if block.section != cur_section or block.page != cur_page:
            flush(False)
            cur_section, cur_page = block.section, block.page
        for u in _units(block, max_tokens - overlap):
            t = count_tokens(u)
            if cur and sum(x[2] for x in cur) + t > max_tokens:
                flush(True)
            cur.append((u, block.page, t))
    flush(False)
    # одинокий заголовок («Частые вопросы») приклеиваем к следующему фрагменту
    merged: list[Piece] = []
    carry = ""
    for p in pieces:
        if carry:
            p.text = f"{carry}\n{p.text}"
            p.tokens = count_tokens(p.text)
            carry = ""
        if p.tokens < 40 and p is not pieces[-1]:
            carry = p.text
            continue
        merged.append(p)
    # дубли, которые иногда даёт перекрытие на очень коротких документах
    seen, out = set(), []
    for p in merged:
        h = text_hash(p.text)
        if h not in seen and p.text.strip():
            seen.add(h)
            out.append(p)
    return out
