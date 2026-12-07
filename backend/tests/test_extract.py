import io

import docx
import openpyxl
import pytest
from fpdf import FPDF

from app.config import APP_DIR
from app.rag.extract import ExtractError, extract, html_title, kind_for

DEMO = APP_DIR / "demo_docs"


def test_kind_for():
    assert kind_for("Прайс.PDF") == "pdf"
    assert kind_for("a.docx") == "docx" and kind_for("b.xlsx") == "xlsx" and kind_for("c.md") == "txt"
    assert kind_for("virus.exe") is None and kind_for("noext") is None


def test_pdf_pages_and_header_removed():
    blocks, pages = extract("pdf", (DEMO / "price-2026.pdf").read_bytes())
    assert pages == 4 and [b.page for b in blocks] == [1, 2, 3, 4]
    assert "11 800" in blocks[0].text
    # колонтитул «Прайс-лист 2026 · стр. N» повторяется на всех страницах и вырезается
    assert all("стр." not in b.text.split("\n")[0] for b in blocks)


def test_docx_sections_and_tables():
    blocks, _ = extract("docx", (DEMO / "delivery-warranty.docx").read_bytes())
    sections = [b.section for b in blocks]
    assert "Доставка" in sections and "Гарантия" in sections
    delivery = next(b for b in blocks if b.section == "Доставка").text
    assert "Направление: Череповец; Стоимость: 9 000 ₽ за рейс" in delivery


def test_xlsx_rows_with_headers():
    blocks, sheets = extract("xlsx", (DEMO / "stock-terms.xlsx").read_bytes())
    assert sheets == 2
    stock = next(b for b in blocks if "Наличие" in b.section)
    assert "Позиция: Двутавр 25Б1; Остаток: 0" in stock.text
    assert stock.section == "лист «Наличие на складе»"


def test_html_strips_navigation_and_scripts():
    html = ("<html><head><title>FAQ</title><script>alert(1)</script></head><body><nav>Меню</nav><main>"
            "<h2>Доставка</h2><p>Возим по области.</p><ul><li>Быстро</li></ul></main><footer>(c)</footer></body></html>")
    blocks, _ = extract("url", html.encode())
    text = "\n".join(b.text for b in blocks)
    assert "Возим по области" in text and "- Быстро" in text
    assert "alert" not in text and "Меню" not in text and "(c)" not in text
    assert html_title(html.encode()) == "FAQ"


def test_txt_markdown_headings_and_cp1251():
    blocks, _ = extract("txt", "# Оплата\nКартой\n# Доставка\nКурьером".encode("cp1251"))
    assert [b.section for b in blocks] == ["Оплата", "Доставка"]


def test_empty_pdf_gives_clear_error():
    pdf = FPDF()
    pdf.add_page()
    with pytest.raises(ExtractError, match="скан"):
        extract("pdf", bytes(pdf.output()))


def test_broken_file_gives_error():
    with pytest.raises(ExtractError):
        extract("docx", b"not a docx at all")


def test_docx_list_and_heading_styles():
    d = docx.Document()
    d.add_heading("Сроки", 1)
    d.add_paragraph("Пункт", style="List Bullet")
    buf = io.BytesIO()
    d.save(buf)
    blocks, _ = extract("docx", buf.getvalue())
    assert blocks[0].section == "Сроки" and "- Пункт" in blocks[0].text


def test_xlsx_skips_empty_sheets():
    wb = openpyxl.Workbook()
    wb.active.append(["Товар", "Цена"])
    wb.active.append(["Болт", 10])
    wb.create_sheet("Пусто")
    buf = io.BytesIO()
    wb.save(buf)
    blocks, _ = extract("xlsx", buf.getvalue())
    assert len(blocks) == 1 and "Товар: Болт; Цена: 10" in blocks[0].text


def test_pdf_table_row_keeps_cells():
    from app.rag.extract import _table_row
    assert _table_row(" Тёплый склад  Каркас, сэндвич-панели 100 мм  от 11 800") == "Тёплый склад | Каркас, сэндвич-панели 100 мм | от 11 800"
    just = "Цена  за  1  м²  площади  застройки.  Включает  проект"   # выравнивание по ширине, не таблица
    assert _table_row(just) == just
    assert _table_row("•  Фундамент и монтаж считаются отдельно") == "•  Фундамент и монтаж считаются отдельно"


def test_local_answer_reads_table_row():
    from app.services.chat import _row_text
    assert _row_text("Тёплый склад | Каркас, сэндвич-панели | **от 11 800 ₽/м²**") == "Тёплый склад: каркас, сэндвич-панели, **от 11 800 ₽/м²**"
    assert _row_text("Профнастил С21 | 0,5 мм, полиэстер RAL | 640 ₽/м²") == "Профнастил С21: 0,5 мм, полиэстер RAL, 640 ₽/м²"
