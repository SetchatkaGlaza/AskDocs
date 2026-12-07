#!/usr/bin/env bash
# Автотесты: pytest (разбор документов, нарезка, поиск, защита, чат, API) и vitest (форматирование, markdown, SSE).
#   ./scripts/test.sh               всё
#   ./scripts/test.sh --backend     только pytest
# PostgreSQL: TEST_DATABASE_URL=postgresql+asyncpg://user:pass@localhost/askdocs_test ./scripts/test.sh
# (DATABASE_URL из .env тесты не трогают, чтобы случайно не очистить рабочую базу; Polza AI в тестах подменяется)
set -euo pipefail
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
cd "$ROOT"
if [ ! -x .venv/bin/python ]; then
  python3 -m venv .venv
fi
.venv/bin/python -m pip install -q -r backend/requirements-dev.txt
(cd backend && ../.venv/bin/python -m pytest -q)
if [ "${1:-}" != "--backend" ]; then
  if command -v npm >/dev/null 2>&1; then
    (cd frontend && { [ -d node_modules ] || npm ci; } && npm test)
  else
    echo "Node.js не найден: тесты фронтенда пропущены"
  fi
fi
