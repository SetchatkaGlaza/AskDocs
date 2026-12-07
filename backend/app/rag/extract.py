"""Извлечение текста из PDF, DOCX, XLSX, TXT и веб-страниц с метками мест для ссылок на источник."""
from __future__ import annotations

import io
import logging
import re
from urllib.parse import urlparse

from .text import Block, clean

log = logging.getLogger("askdocs.extract")


class ExtractError(Exception):
    pass


KINDS = {".pdf": "pdf", ".docx": "docx", ".xlsx": "xlsx", ".xlsm": "xlsx", ".txt": "txt", ".md": "txt",
         ".html": "url", ".htm": "url"}


def kind_for(filename: str) -> str | None:
    m = re.search(r"\.[A-Za-z0-9]+$", filename or "")
    return KINDS.get(m.group(0).lower()) if m else None


def extract(kind: str, data: bytes, source_url: str = "") -> tuple[list[Block], int]:
    """Возвращает блоки текста и число страниц (для PDF) или листов/разделов."""
    fn = {"pdf": pdf_blocks, "docx": docx_blocks, "xlsx": xlsx_blocks, "txt": txt_blocks, "url": html_blocks}.get(kind)
    if not fn:
        raise ExtractError("Неподдерживаемый формат")
    try:
        blocks, pages = fn(data) if kind != "url" else fn(data, source_url)
    except ExtractError:
        raise
    except Exception as exc:  # noqa: BLE001
        log.warning("Не удалось разобрать %s: %s", kind, exc)
        raise ExtractError(f"Не удалось прочитать файл: {exc.__class__.__name__}") from exc
    blocks = [b for b in blocks if b.text.strip()]
    if not blocks:
        raise ExtractError("В файле не найден текст. Если это скан, нужен PDF с текстовым слоем")
    return blocks, pages


def pdf_blocks(data: bytes) -> tuple[list[Block], int]:
    from pypdf import PdfReader

    reader = PdfReader(io.BytesIO(data))
    if reader.is_encrypted:
        try:
            reader.decrypt("")
        except Exception:  # noqa: BLE001
            raise ExtractError("PDF защищён паролем") from None
    texts = []
    for page in reader.pages:
        txt = page.extract_text() or ""
        texts.append(re.sub(r"-\n(?=[а-яa-z])", "", txt))     # переносы слов
    # колонтитулы: строки, которые повторяются на большинстве страниц (номера страниц не в счёт)
    repeated: set[str] = set()
    if len(texts) >= 3:
        from collections import Counter

        cnt = Counter(k for t in texts for k in {_norm_line(x) for x in t.splitlines() if x.strip()})
        repeated = {k for k, n in cnt.items() if n >= max(3, len(texts) * 0.6)}
    blocks = []
    for i, txt in enumerate(texts, start=1):
        lines = [_table_row(x) for x in txt.splitlines() if _norm_line(x) not in repeated]
        blocks.append(Block(clean("\n".join(lines)), page=i))
    return blocks, len(reader.pages)


def _table_row(line: str) -> str:
    """Строка таблицы из PDF: ячейки разделены двумя и более пробелами. Сохраняем границы как « | »,
    иначе «Тёплый склад» и «Каркас, сэндвич-панели» сливаются в одну фразу.
    Выровненный по ширине текст («Цена  за  1  м²») не трогаем: там почти все ячейки из одного слова."""
    cells = [c for c in re.split(r"\s{2,}", line.strip()) if c]
    if not 2 <= len(cells) <= 6 or sum(len(c.split()) for c in cells) / len(cells) < 1.5:
        return line
    if cells[0] in "•-–":
        return line
    return " | ".join(cells)


def _norm_line(line: str) -> str:
    return re.sub(r"\d+", "#", line.strip().lower())


def docx_blocks(data: bytes) -> tuple[list[Block], int]:
    import docx
    from docx.table import Table
    from docx.text.paragraph import Paragraph

    d = docx.Document(io.BytesIO(data))
    blocks: list[Block] = []
    section, buf = "", []

    def flush():
        if buf:
            blocks.append(Block(clean("\n".join(buf)), section=section))
            buf.clear()

    for el in d.element.body.iterchildren():
        tag = el.tag.rsplit("}", 1)[-1]
        if tag == "p":
            p = Paragraph(el, d)
            text = p.text.strip()
            if not text:
                continue
            style = (p.style.name or "").lower() if p.style is not None else ""
            if style.startswith(("heading", "заголовок", "title")):
                flush()
                section = text[:200]
                buf.append(text)
            else:
                prefix = "- " if "list" in style else ""
                buf.append(prefix + text)
        elif tag == "tbl":
            t = Table(el, d)
            rows = [[c.text.strip() for c in r.cells] for r in t.rows]
            buf.extend(_table_lines(rows))
    flush()
    return blocks, len({b.section for b in blocks})


def _table_lines(rows: list[list[str]]) -> list[str]:
    """Строка таблицы -> «Колонка: значение; Колонка: значение», чтобы фрагмент был понятен без шапки."""
    rows = [r for r in rows if any(c.strip() for c in r)]
    if not rows:
        return []
    head = rows[0]
    out = []
    for r in rows[1:] if len(rows) > 1 else rows:
        parts = []
        for i, c in enumerate(r):
            c = str(c).strip()
            if not c or (i > 0 and c == r[i - 1]):     # объединённые ячейки docx повторяют текст
                continue
            h = head[i].strip() if i < len(head) and len(rows) > 1 else ""
            parts.append(f"{h}: {c}" if h and h != c else c)
        if parts:
            out.append("; ".join(parts))
    return out


def _cell(v) -> str:
    if v is None:
        return ""
    if isinstance(v, float):
        return f"{v:,.2f}".replace(",", " ").replace(".00", "").replace(".", ",")
    if isinstance(v, int):
        return f"{v:,}".replace(",", " ")
    return str(v).strip()


def xlsx_blocks(data: bytes) -> tuple[list[Block], int]:
    import openpyxl

    wb = openpyxl.load_workbook(io.BytesIO(data), read_only=True, data_only=True)
    blocks = []
    for ws in wb.worksheets:
        rows = [[_cell(v) for v in r] for r in ws.iter_rows(values_only=True)]
        rows = [r for r in rows if any(r)]
        if not rows:
            continue
        # шапка: первая строка, где заполнено хотя бы 2 ячейки
        hi = next((i for i, r in enumerate(rows) if sum(1 for c in r if c) >= 2), 0)
        title = [" ".join(c for c in r if c) for r in rows[:hi]]
        lines = title + _table_lines(rows[hi:])
        # по 25 строк в блоке: так строки одного товара не разъезжаются по фрагментам
        for i in range(0, len(lines), 25):
            blocks.append(Block("\n".join(lines[i:i + 25]), section=f"лист «{ws.title}»"))
    wb.close()
    return blocks, len(wb.sheetnames)


def txt_blocks(data: bytes) -> tuple[list[Block], int]:
    for enc in ("utf-8-sig", "cp1251"):
        try:
            text = data.decode(enc)
            break
        except UnicodeDecodeError:
            continue
    else:
        text = data.decode("utf-8", "replace")
    blocks, section, buf = [], "", []
    for line in text.splitlines():
        m = re.match(r"^#{1,3}\s+(.+)", line)
        if m:
            if buf:
                blocks.append(Block(clean("\n".join(buf)), section=section))
                buf = []
            section = m.group(1).strip()[:200]
        buf.append(line)
    if buf:
        blocks.append(Block(clean("\n".join(buf)), section=section))
    return blocks, 1


def html_blocks(data: bytes, source_url: str = "") -> tuple[list[Block], int]:
    from bs4 import BeautifulSoup

    soup = BeautifulSoup(data, "lxml")
    for t in soup(["script", "style", "noscript", "svg", "iframe", "form", "nav", "footer", "header", "aside"]):
        t.decompose()
    main = soup.find("main") or soup.find("article") or soup.body or soup
    blocks: list[Block] = []
    section = (soup.title.string or "").strip() if soup.title and soup.title.string else ""
    buf: list[str] = []
    for el in main.find_all(["h1", "h2", "h3", "p", "li", "tr", "dt", "dd", "blockquote", "pre"]):
        if el.find_parent(["li", "tr"]) is not None and el.name != "tr":
            continue
        if el.name in ("h1", "h2", "h3"):
            if buf:
                blocks.append(Block(clean("\n".join(buf)), section=section))
                buf = []
            section = el.get_text(" ", strip=True)[:200]
            buf.append(section)
        elif el.name == "tr":
            cells = [c.get_text(" ", strip=True) for c in el.find_all(["td", "th"])]
            if any(cells):
                buf.append(" | ".join(cells))
        else:
            t = el.get_text(" ", strip=True)
            if t:
                buf.append(("- " if el.name == "li" else "") + t)
    if buf:
        blocks.append(Block(clean("\n".join(buf)), section=section))
    if not blocks:
        blocks = [Block(clean(main.get_text("\n", strip=True)), section=section)]
    return blocks, 1


def url_name(url: str, title: str = "") -> str:
    p = urlparse(url)
    return (title or (p.netloc + p.path)).strip()[:200]


def html_title(data: bytes) -> str:
    m = re.search(rb"<title[^>]*>(.*?)</title>", data[:20000], re.I | re.S)
    if not m:
        return ""
    for enc in ("utf-8", "cp1251"):
        try:
            return re.sub(r"\s+", " ", m.group(1).decode(enc)).strip()[:200]
        except UnicodeDecodeError:
            continue
    return ""
