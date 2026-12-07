"""Точка входа: API, виджет для сайтов, демо-сайт завода и собранная админка в одном процессе."""
from __future__ import annotations

import logging
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse, RedirectResponse
from fastapi.staticfiles import StaticFiles
from sqlalchemy import func, select

from .api import admin, public
from .config import APP_DIR, settings
from .db import init_db, session_scope
from .models import Bot

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
log = logging.getLogger("askdocs")
for noisy in ("fontTools", "fpdf", "httpx", "pypdf"):
    logging.getLogger(noisy).setLevel(logging.WARNING)
WEB_DIR = APP_DIR / "web"


@asynccontextmanager
async def lifespan(app: FastAPI):
    settings.files_dir.mkdir(parents=True, exist_ok=True)
    await init_db()
    if settings.seed_demo:
        async with session_scope() as s:
            empty = not await s.scalar(select(func.count(Bot.id)))
        if empty:
            from .seed import seed

            log.info("Пустая база: загружаю демо-бота, документы и историю диалогов…")
            await seed()
    if settings.admin_password == "admin123":
        log.warning("Стандартный пароль админки! Смените ADMIN_PASSWORD в .env перед публикацией")
    mode = "Polza AI" if settings.polza_api_key else "демо-режим без ключа (ключ можно ввести в админке)"
    log.info("AskDocs: http://localhost:%s  демо-сайт: /demo  админка: /admin (логин %s), ИИ: %s",
             settings.port, settings.admin_login, mode)
    yield


app = FastAPI(title="AskDocs API", version="1.0.0", lifespan=lifespan,
              description="ИИ-консультант для сайта по документам компании (RAG). Виджет: /api/v1, "
                          "админка: /api/admin (POST /api/auth/login → Bearer-токен).")

# Виджет работает на чужих доменах: публичное API открыто для любых сайтов (без cookie)
app.add_middleware(CORSMiddleware, allow_origins=[o.strip() for o in settings.cors_origins.split(",")],
                   allow_methods=["GET", "POST"], allow_headers=["Content-Type"])

for r in (public.router, admin.router):
    app.include_router(r)

if (WEB_DIR / "assets").exists():
    app.mount("/assets", StaticFiles(directory=WEB_DIR / "assets"), name="assets")


@app.middleware("http")
async def headers(request: Request, call_next):
    resp = await call_next(request)
    path = request.url.path
    if path.startswith("/admin"):
        resp.headers["X-Frame-Options"] = "SAMEORIGIN"
    if path == "/widget.js":
        resp.headers["Access-Control-Allow-Origin"] = "*"
        resp.headers["Cache-Control"] = "public, max-age=300"
    resp.headers.setdefault("X-Content-Type-Options", "nosniff")
    return resp


@app.get("/health", include_in_schema=False)
async def health():
    return {"ok": True}


@app.get("/", include_in_schema=False)
async def root():
    return RedirectResponse("/demo/")


@app.get("/{path:path}", include_in_schema=False)
async def spa(path: str, request: Request):
    if path.startswith(("api/", "assets/")):
        return JSONResponse({"detail": "Not Found"}, status_code=404)
    if path == "demo":
        return RedirectResponse("/demo/")
    f = WEB_DIR / path
    if path.endswith("/"):
        f = f / "index.html"
    if f.is_file() and WEB_DIR in f.resolve().parents:
        return FileResponse(f, headers={"Cache-Control": "no-cache"} if f.suffix == ".html" else None)
    index = WEB_DIR / "index.html"
    if path.startswith("admin") and index.exists():
        return FileResponse(index, headers={"Cache-Control": "no-cache"})
    if index.exists():
        return JSONResponse({"detail": "Not Found"}, status_code=404)
    return JSONResponse({"detail": "Фронтенд не собран: запустите scripts/run.sh --build"}, status_code=503)
