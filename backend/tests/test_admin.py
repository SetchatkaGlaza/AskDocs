from datetime import datetime

from app.services import leads as leads_svc
from app.services import notify
from tests.conftest import ask

BOT = "promkarkas"


async def test_admin_requires_auth(client):
    assert (await client.get("/api/admin/overview")).status_code == 401
    r = await client.post("/api/auth/login", json={"login": "admin", "password": "wrong"})
    assert r.status_code == 401
    r = await client.get("/api/admin/overview", headers={"Authorization": "Bearer junk"})
    assert r.status_code == 401


async def test_login_rate_limited(client):
    for _ in range(10):
        await client.post("/api/auth/login", json={"login": "a", "password": "b"})
    r = await client.post("/api/auth/login", json={"login": "admin", "password": "admin123"})
    assert r.status_code == 429


async def test_system_info(admin):
    d = (await admin.get("/api/admin/system")).json()
    assert d["mode"] == "demo" and d["bots"][0]["id"] == BOT
    assert d["limits"] == {"history": 10, "rate": 20, "window": 600, "chunk_tokens": 800, "chunk_overlap": 120, "top_k": 8}


async def test_overview_has_demo_history(admin):
    d = (await admin.get("/api/admin/overview?days=30")).json()
    k = d["kpi"]
    assert k["dialogs"] > 50 and k["leads"] > 5 and 50 < k["answer_rate"] < 100 and k["cost"] > 0
    assert len(d["series"]) == 30 and d["kb"]["documents"] == 4 and d["kb"]["chunks"] > 10
    assert d["top_unanswered"] and d["top_unanswered"][0]["count"] >= 1


async def test_usage_by_day(admin):
    d = (await admin.get("/api/admin/usage?days=30")).json()
    assert len(d["series"]) == 30 and d["totals"]["cost"] > 0 and d["totals"]["requests"] > 50
    kinds = {m["kind"] for m in d["models"]}
    assert kinds == {"chat", "embed"} and d["budget"] == 300_000


async def test_sandbox_search(admin):
    r = await admin.post(f"/api/admin/bots/{BOT}/search", json={"query": "доставка в Череповец"})
    d = r.json()
    assert d["would_answer"] and d["hits"][0]["section"] == "Доставка" and d["threshold"] == 0.22
    assert {"vector", "fts", "score", "passed", "source"} <= set(d["hits"][0])
    assert "9 000" in d["preview"]
    r = await admin.post(f"/api/admin/bots/{BOT}/search", json={"query": "доставка в Череповец", "threshold": 0.95})
    assert r.json()["would_answer"] is False


async def test_conversations_filters(admin):
    await ask(admin, "Делаете кованые ворота?")
    d = (await admin.get("/api/admin/conversations?filter=unanswered")).json()
    assert d["total"] >= 1 and all(c["unanswered"] > 0 for c in d["items"])
    assert d["counts"]["all"] >= d["counts"]["unanswered"] >= 1
    d = (await admin.get("/api/admin/conversations?filter=leads&size=5")).json()
    assert all(c["has_lead"] for c in d["items"])
    d = (await admin.get("/api/admin/conversations?q=кованые")).json()
    cid = d["items"][0]["id"]
    full = (await admin.get(f"/api/admin/conversations/{cid}")).json()
    assert full["messages"][0]["text"] == "Делаете кованые ворота?" and full["messages"][1]["answered"] is False
    assert (await admin.delete(f"/api/admin/conversations/{cid}")).status_code == 204
    assert (await admin.get(f"/api/admin/conversations/{cid}")).status_code == 404


async def test_lead_form_validation_and_honeypot(client):
    url = f"/api/v1/bots/{BOT}/leads"
    r = await client.post(url, json={"name": "Иван", "phone": "123"})
    assert r.status_code == 422
    r = await client.post(url, json={"name": "Бот", "phone": "+7 921 000-00-00", "website": "spam.example"})
    assert r.json() == {"ok": True, "id": 0}
    r = await client.post(url, json={"name": "Иван", "phone": "+7 921 000-55-66", "comment": "Нужен ангар"})
    assert r.status_code == 200 and r.json()["id"] > 0


async def test_lead_from_form_attaches_conversation(admin):
    _, ev, _ = await ask(admin, "Сколько стоит тёплый склад?")
    cid = ev[0]["conversation_id"]
    r = await admin.post(f"/api/v1/bots/{BOT}/leads", json={"name": "Ольга", "phone": "+7 911 000-11-22",
                                                            "conversation_id": cid})
    lead_id = r.json()["id"]
    d = (await admin.get("/api/admin/leads?q=Ольга")).json()
    lead = next(x for x in d["items"] if x["id"] == lead_id)
    assert lead["conversation_id"] == cid and lead["comment"] == "Сколько стоит тёплый склад?" and lead["source"] == "form"
    conv = (await admin.get(f"/api/admin/conversations/{cid}")).json()
    assert conv["leads"][0]["id"] == lead_id


async def test_leads_status_and_csv(admin):
    d = (await admin.get("/api/admin/leads?size=3")).json()
    assert d["total"] > 5 and len(d["items"]) == 3 and sum(d["by_status"].values()) == d["total"]
    lid = d["items"][0]["id"]
    r = await admin.patch(f"/api/admin/leads/{lid}", json={"status": "won", "note": "Договор подписан"})
    assert r.json()["status"] == "won"
    assert (await admin.patch(f"/api/admin/leads/{lid}", json={"status": "bad"})).status_code == 422
    r = await admin.get("/api/admin/leads.csv?status=won")
    assert r.status_code == 200 and r.content.startswith("\ufeff".encode())
    text = r.content.decode("utf-8-sig")
    assert text.splitlines()[0].startswith("№;Дата;Имя;Телефон") and "Договор подписан" in text


async def test_csv_by_token_query(client, admin):
    token = admin.headers["Authorization"][7:]
    async with __import__("httpx").AsyncClient(transport=client._transport, base_url="http://test") as c:
        r = await c.get(f"/api/admin/leads.csv?token={token}")
    assert r.status_code == 200


async def test_lead_telegram_notification(admin, monkeypatch):
    sent = []

    async def fake_send(token, chat_id, text, client=None):
        sent.append((token, chat_id, text))
        return True
    monkeypatch.setattr(notify, "send_telegram", fake_send)
    r = await admin.post("/api/admin/leads/1/telegram")
    assert r.status_code == 422                        # Telegram ещё не настроен
    await admin.put("/api/admin/settings/notify", json={"tg_bot_token": "123:ABCDEFGHIJKLMNOP", "tg_chat_id": "-100500"})
    _, ev, _ = await ask(admin, "Какая гарантия на металлокаркас?")
    r = await admin.post(f"/api/v1/bots/{BOT}/leads", json={"name": "Пётр", "phone": "+7 900 000-12-12",
                                                            "conversation_id": ev[0]["conversation_id"]})
    ok = await leads_svc.notify_lead(r.json()["id"])
    assert ok and sent[-1][:2] == ("123:ABCDEFGHIJKLMNOP", "-100500")
    text = sent[-1][2]
    assert "Новая заявка из чата" in text and "Пётр" in text and "Какая гарантия на металлокаркас?" in text
    d = (await admin.get("/api/admin/leads?q=Пётр")).json()
    assert d["items"][0]["tg_sent"] is True
    r = await admin.get("/api/admin/settings/notify")
    assert r.json()["tg_bot_token"] == "123:AB…MNOP" and r.json()["has_token"]
    # маска обратно не затирает токен
    await admin.put("/api/admin/settings/notify", json={"tg_bot_token": "123:AB…MNOP", "tg_chat_id": "-100500"})
    assert (await admin.get("/api/admin/settings/notify")).json()["has_token"]
    await admin.put("/api/admin/settings/notify", json={"tg_bot_token": "", "tg_chat_id": ""})


def test_lead_text_escapes_html():
    t = notify.lead_text({"id": 7, "bot": "Бот", "name": "<b>Хакер</b>", "phone": "+7", "comment": "a & b",
                          "source": "ai", "dialog": [{"role": "user", "text": "<script>"}]})
    assert "&lt;b&gt;Хакер" in t and "a &amp; b" in t and "&lt;script&gt;" in t and "ИИ распознал" in t


async def test_ai_settings_mask_and_test(admin, fake_llm, monkeypatch):
    r = await admin.put("/api/admin/settings/ai", json={"api_key": "pz-1234567890abcdef", "threshold": 0.3,
                                                        "chat_model": "deepseek/deepseek-v4-flash"})
    d = r.json()
    assert d["has_key"] and d["key_mask"] == "pz-123…cdef" and "1234567890" not in str(d)
    assert d["chat_model"] == "deepseek/deepseek-v4-flash" and d["threshold"] == 0.3
    sys = (await admin.get("/api/admin/system")).json()
    assert sys["mode"] == "polza" and sys["key_source"] == "admin"
    fake_llm()
    r = await admin.post("/api/admin/settings/ai/test")
    assert r.json()["ok"] and r.json()["dims"] == 768
    await admin.put("/api/admin/settings/ai", json={"api_key": "", "threshold": 0, "chat_model": ""})
    from app.llm import polza
    from app.services import chat
    monkeypatch.setattr(chat, "client_factory", polza.get_client)
    assert (await admin.get("/api/admin/system")).json()["mode"] == "demo"
    r = await admin.post("/api/admin/settings/ai/test")
    assert r.status_code == 422


async def test_ai_settings_validation(admin):
    assert (await admin.put("/api/admin/settings/ai", json={"threshold": 2})).status_code == 422


async def test_bot_update_and_validation(admin):
    r = await admin.put(f"/api/admin/bots/{BOT}", json={"config": {"color": "#123456", "suggestions": ["  а ", "", "б"],
                                                                     "unknown": 1}})
    cfg = r.json()["config"]
    assert cfg["color"] == "#123456" and cfg["suggestions"] == ["а", "б"] and "unknown" not in cfg
    assert 'data-bot="promkarkas"' in r.json()["embed_code"]
    assert (await admin.put(f"/api/admin/bots/{BOT}", json={"config": {"color": "red"}})).status_code == 422
    await admin.put(f"/api/admin/bots/{BOT}", json={"config": {"color": "#ea580c", "suggestions": [
        "Сколько стоит тёплый склад?", "Доставка в Череповец", "Какая гарантия на каркас?", "Есть профнастил С21 в наличии?"]}})


async def test_create_second_bot_isolated(admin):
    r = await admin.post("/api/admin/bots", json={"id": "auto-service", "name": "Автосервис"})
    assert r.status_code == 201
    assert (await admin.post("/api/admin/bots", json={"id": "auto-service", "name": "x"})).status_code == 409
    assert (await admin.post("/api/admin/bots", json={"id": "Bad Id", "name": "x"})).status_code == 422
    _, events, answer = await ask(admin, "Сколько стоит доставка в Череповец?", bot="auto-service")
    assert answer.startswith("Уточню у менеджера")     # у нового бота своя пустая база знаний


async def test_models_endpoint_handles_offline(admin, monkeypatch):
    from app.llm import polza

    async def boom(self, kind="chat"):
        raise RuntimeError("offline")
    monkeypatch.setattr(polza.PolzaClient, "models", boom)
    from app.api import admin as admin_api
    admin_api._models_cache.clear()
    assert (await admin.get("/api/admin/models?kind=chat")).json() == []


async def test_health_and_widget_headers(client):
    assert (await client.get("/health")).json() == {"ok": True}
    r = await client.options(f"/api/v1/bots/{BOT}/chat", headers={"Origin": "https://client-site.example",
                                                                  "Access-Control-Request-Method": "POST",
                                                                  "Access-Control-Request-Headers": "content-type"})
    assert r.headers.get("access-control-allow-origin") in ("*", "https://client-site.example")


async def test_lead_detail_with_dialog(admin):
    items = (await admin.get("/api/admin/leads", params={"size": 50})).json()["items"]
    lead = next(x for x in items if x["conversation_id"])
    r = await admin.get(f"/api/admin/leads/{lead['id']}")
    assert r.status_code == 200
    d = r.json()
    assert d["id"] == lead["id"] and d["messages"] and d["messages"][0]["role"] == "user"
    assert (await admin.get("/api/admin/leads/999999")).status_code == 404


async def test_demo_reset_keeps_settings(admin):
    await admin.put("/api/admin/settings/notify", json={"tg_chat_id": "-100777"})
    await admin.post("/api/admin/leads/1/telegram")      # не важно, что ответит: проверяем только сброс
    r = await admin.post("/api/admin/demo/reset")
    assert r.status_code == 200
    assert (await admin.get("/api/admin/settings/notify")).json()["tg_chat_id"] == "-100777"
    docs = (await admin.get("/api/admin/bots/promkarkas/documents")).json()
    assert len(docs) == 4 and all(d["status"] == "ready" for d in docs)
    await admin.put("/api/admin/settings/notify", json={"tg_chat_id": ""})
