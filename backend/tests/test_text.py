from app.rag.search import source_label
from app.rag.text import Block, chunk_blocks, count_tokens, stem, terms, text_hash


def test_count_tokens_cyrillic_denser_than_latin():
    ru = count_tokens("металлоконструкции")
    en = count_tokens("construction")
    assert ru >= 4 and en <= 3


def test_count_tokens_punctuation_and_numbers():
    assert count_tokens("Цена: 6 900 ₽/м².") >= 6


def test_terms_drop_stopwords_and_stem():
    t = terms("Сколько стоит профнастила С21 с доставкой в Череповец?")
    assert "профнаст" in t and "с21" in t and "череповец" in t
    assert all(x not in t for x in ("сколько", "стоит", "в"))


def test_stem_same_for_word_forms():
    assert stem("доставка") == stem("доставку") == stem("доставкой")
    assert stem("ёлка") == stem("елка")


def test_compound_words_split():
    assert stem("каркас") in terms("металлокаркас зданий")


def test_numbers_normalized():
    assert terms("0,5 мм") == terms("0.5 мм")


def test_text_hash_ignores_whitespace():
    assert text_hash("a  b\nc") == text_hash("a b c")


def _long_text(n_par=40):
    return "\n\n".join(f"Абзац {i}. " + " ".join(["металлоконструкции завода надёжные"] * 25) + "." for i in range(n_par))


def test_chunks_respect_limit_and_overlap():
    pieces = chunk_blocks([Block(_long_text(), page=1)], max_tokens=800, overlap=120)
    assert len(pieces) > 3
    assert all(p.tokens <= 800 for p in pieces)
    # соседние фрагменты перекрываются: начало следующего есть в конце предыдущего
    first_line = pieces[1].text.split("\n")[0]
    assert first_line in pieces[0].text


def test_chunks_do_not_cross_pages_or_sections():
    blocks = [Block("Страница один. " * 30, page=1), Block("Страница два. " * 30, page=2),
              Block("Раздел А " * 30, section="А"), Block("Раздел Б " * 30, section="Б")]
    pieces = chunk_blocks(blocks)
    assert [p.page_from for p in pieces[:2]] == [1, 2]
    assert {p.section for p in pieces[2:]} == {"А", "Б"}


def test_lonely_heading_is_merged():
    pieces = chunk_blocks([Block("Частые вопросы", section="x"), Block("Ответ " * 60, section="y")])
    assert len(pieces) == 1 and pieces[0].text.startswith("Частые вопросы")


def test_huge_paragraph_is_split_by_words():
    pieces = chunk_blocks([Block(" ".join(f"слово{i}" for i in range(3000)))], max_tokens=300, overlap=40)
    assert len(pieces) >= 8 and all(p.tokens <= 300 for p in pieces)


def test_source_label_variants():
    assert source_label("Прайс.pdf", "pdf", 2, 2, "") == "Прайс.pdf, стр. 2"
    assert source_label("Прайс.pdf", "pdf", 2, 3, "") == "Прайс.pdf, стр. 2-3"
    assert source_label("Условия.docx", "docx", None, None, "Гарантия") == "Условия.docx, раздел «Гарантия»"
    assert source_label("Склад.xlsx", "xlsx", None, None, "лист «Остатки»") == "Склад.xlsx, лист «Остатки»"
