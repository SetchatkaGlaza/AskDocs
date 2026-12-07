import pytest

from app.db import session_scope
from app.rag import search
from app.rag.embed import LOCAL_MODEL, local_vector

BOT = "promkarkas"

CASES = [
    ("Сколько стоит доставка в Череповец?", "Доставка, оплата и гарантия.docx", "Доставка"),
    ("Какая гарантия на металлокаркас?", "Доставка, оплата и гарантия.docx", "Гарантия"),
    ("Есть профнастил С21 в наличии?", "Наличие и сроки.xlsx", "лист «Наличие на складе»"),
    ("цена профнастила НС35 0,7", "Прайс-лист 2026.pdf", ""),
    ("Можно ли строить зимой?", "Частые вопросы - ПромКаркас", "Можно ли строить зимой?"),
    ("Есть двутавр 25Б1?", "Наличие и сроки.xlsx", "лист «Наличие на складе»"),
]


@pytest.mark.parametrize("q,doc,section", CASES)
async def test_demo_questions_find_right_document(q, doc, section):
    async with session_scope() as s:
        hits, info = await search.search(s, BOT, q, None, 8, 0.22)
    assert hits and hits[0].passed
    assert hits[0].doc_name == doc
    assert hits[0].section == section
    assert info["model"] == LOCAL_MODEL


@pytest.mark.parametrize("q", ["Кто президент Франции?", "Погода в Москве", "Делаете кованые ворота?",
                               "Можно оплатить криптовалютой?", "Есть вакансии монтажников?"])
async def test_unrelated_questions_below_threshold(q):
    async with session_scope() as s:
        hits, _ = await search.search(s, BOT, q, None, 8, 0.22)
    assert not any(h.passed for h in hits)


async def test_hits_sorted_and_scored_in_range():
    async with session_scope() as s:
        hits, _ = await search.search(s, BOT, "доставка профнастила", None, 8, 0.22)
    assert len(hits) <= 8
    assert [h.score for h in hits] == sorted([h.score for h in hits], reverse=True)
    assert all(0 <= h.vector <= 1 and 0 <= h.fts <= 1 for h in hits)


async def test_threshold_controls_passed_flag():
    async with session_scope() as s:
        hits, _ = await search.search(s, BOT, "доставка в Череповец", None, 8, 0.99)
    assert hits and not any(h.passed for h in hits)


async def test_empty_query_and_unknown_bot():
    async with session_scope() as s:
        assert (await search.search(s, BOT, "   ", None))[0] == []
        assert (await search.search(s, "nobody", "доставка", None))[0] == []


async def test_index_cache_and_invalidate():
    async with session_scope() as s:
        a = await search.load_index(s, BOT)
        b = await search.load_index(s, BOT)
        assert a is b
        search.invalidate(BOT)
        c = await search.load_index(s, BOT)
        assert c is not a and c.size == a.size


async def test_fts_only_when_index_built_by_polza_and_no_key():
    async with session_scope() as s:
        idx = await search.load_index(s, BOT)
        saved = idx.matrices.pop(LOCAL_MODEL)
        idx.matrices["openai/text-embedding-3-small"] = saved
        old_models = idx.models
        idx.models = ["openai/text-embedding-3-small"] * idx.size
        try:
            hits, info = await search.search(s, BOT, "доставка в Череповец", None, 8, 0.22)
            assert info["mode"] == "fts"
            assert hits[0].vector == 0 and hits[0].section == "Доставка"
        finally:
            idx.matrices = {LOCAL_MODEL: saved}
            idx.models = old_models
            search.invalidate(BOT)


def test_local_vector_normalized_and_similar_for_word_forms():
    a, b, c = local_vector("доставка профнастила"), local_vector("доставку профнастила"), local_vector("гарантия")
    assert abs(float((a ** 2).sum()) - 1) < 1e-5
    assert float(a @ b) > 0.9 > float(a @ c)



async def test_filler_verbs_do_not_block_strict_mode(admin):
    r = await admin.post("/api/admin/bots/promkarkas/search", json={"query": "сколько ждать расчёт", "k": 4})
    d = r.json()
    assert d["would_answer"] and "1 рабочий день" in d["preview"]
