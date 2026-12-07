"""Авторизация админки: JWT в заголовке Authorization: Bearer <token>."""
from __future__ import annotations

import hmac
import time

import jwt
from fastapi import Depends, HTTPException, Request, status

from ..config import settings

ALGO = "HS256"


def make_token(login: str) -> str:
    now = int(time.time())
    return jwt.encode({"sub": login, "iat": now, "exp": now + settings.jwt_ttl_hours * 3600},
                      settings.get_jwt_secret(), algorithm=ALGO)


def check_password(login: str, password: str) -> bool:
    return hmac.compare_digest(login.encode(), settings.admin_login.encode()) and \
        hmac.compare_digest(password.encode(), settings.admin_password.encode())


def _token_from(request: Request) -> str:
    h = request.headers.get("authorization", "")
    if h.lower().startswith("bearer "):
        return h[7:].strip()
    # для открытия PDF и выгрузки CSV по прямой ссылке
    return request.query_params.get("token", "")


async def require_admin(request: Request) -> str:
    token = _token_from(request)
    if not token:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Нужно войти")
    try:
        data = jwt.decode(token, settings.get_jwt_secret(), algorithms=[ALGO])
    except jwt.PyJWTError:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Сессия истекла, войдите снова") from None
    return str(data.get("sub", ""))


Admin = Depends(require_admin)


def client_ip(request: Request) -> str:
    fwd = request.headers.get("x-forwarded-for", "")
    if fwd:
        return fwd.split(",")[0].strip()
    return request.client.host if request.client else ""
