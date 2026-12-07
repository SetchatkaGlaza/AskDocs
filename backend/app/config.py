"""Настройки из переменных окружения и файла .env (см. .env.example в корне проекта)."""
from __future__ import annotations

import secrets
from functools import lru_cache
from pathlib import Path

from pydantic import field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

BACKEND_DIR = Path(__file__).resolve().parent.parent
ROOT_DIR = BACKEND_DIR.parent
APP_DIR = BACKEND_DIR / "app"


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=(ROOT_DIR / ".env", BACKEND_DIR / ".env"),
        env_file_encoding="utf-8",
        extra="ignore",
    )

    # Публичный адрес сервиса: подставляется в код виджета
    public_url: str = "http://localhost:8040"

    # Админка
    admin_login: str = "admin"
    admin_password: str = "admin123"
    jwt_secret: str = ""
    jwt_ttl_hours: int = 72

    # База
    database_url: str = ""
    data_dir: Path = BACKEND_DIR / "data"

    # Polza AI: единственный внешний сервис. Без ключа работает демо-режим (локальный поиск и ответы из фрагментов)
    polza_api_key: str = ""
    polza_base_url: str = "https://polza.ai/api/v1"
    chat_model: str = "openai/gpt-5-mini"
    embed_model: str = "openai/text-embedding-3-small"
    embed_dimensions: int = 0              # 0 = размер по умолчанию у модели
    llm_timeout: float = 60.0
    # Цены для учёта расходов, если Polza не вернула cost_rub (₽ за 1 млн токенов)
    chat_price_in: float = 15.2
    chat_price_out: float = 121.8
    embed_price: float = 2.44

    # RAG
    chunk_tokens: int = 800
    chunk_overlap: int = 120
    top_k: int = 8
    max_upload_mb: int = 20
    allow_private_urls: bool = False       # разрешить индексировать адреса локальной сети (для разработки)

    # Сессия и защита
    history_messages: int = 10             # сколько последних сообщений диалога видит модель
    rate_limit_messages: int = 20          # сообщений с одного IP...
    rate_limit_window_sec: int = 600       # ...за 10 минут
    daily_token_budget: int = 300_000      # после лимита бот отвечает в экономном режиме без LLM
    max_message_chars: int = 1000

    # Уведомления менеджеру (можно задать и в админке)
    tg_bot_token: str = ""
    tg_chat_id: str = ""

    cors_origins: str = "*"
    seed_demo: bool = True
    demo_reset: bool = True                # кнопка «Вернуть демо-данные» в админке; на проде клиента выключить
    port: int = 8040
    timezone: str = "Europe/Moscow"
    background_tasks: bool = True          # индексация в фоне; в тестах выключено, всё синхронно

    @field_validator("data_dir", mode="before")
    @classmethod
    def _data_dir(cls, v):
        p = Path(v) if v else BACKEND_DIR / "data"
        if not p.is_absolute():
            p = (ROOT_DIR / p).resolve()
        return p

    @property
    def db_url(self) -> str:
        url = self.database_url.strip()
        if not url:
            return f"sqlite+aiosqlite:///{self.data_dir / 'askdocs.db'}"
        if url.startswith("postgres://"):
            url = "postgresql://" + url[len("postgres://"):]
        if url.startswith("postgresql://"):
            url = "postgresql+asyncpg://" + url[len("postgresql://"):]
        if url.startswith("sqlite:///"):
            url = "sqlite+aiosqlite:///" + url[len("sqlite:///"):]
        return url

    @property
    def files_dir(self) -> Path:
        return self.data_dir / "files"

    @property
    def base_url(self) -> str:
        return self.public_url.rstrip("/")

    def get_jwt_secret(self) -> str:
        if self.jwt_secret:
            return self.jwt_secret
        self.data_dir.mkdir(parents=True, exist_ok=True)
        f = self.data_dir / ".jwt_secret"
        if not f.exists():
            f.write_text(secrets.token_urlsafe(48))
        return f.read_text().strip()


@lru_cache
def get_settings() -> Settings:
    return Settings()


settings = get_settings()
