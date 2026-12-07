#!/usr/bin/env bash
# Запуск AskDocs: создаёт .venv, ставит зависимости и запускает сервер на http://localhost:8040
#   ./scripts/run.sh            обычный запуск
#   ./scripts/run.sh --reset    удалить базу и заново загрузить демо-документы, диалоги и заявки
#   ./scripts/run.sh --build    пересобрать фронтенд (нужен Node.js 20+)
set -euo pipefail
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
cd "$ROOT"
PORT="${PORT:-8040}"

for arg in "$@"; do
  case "$arg" in
    --reset) echo "-> Удаляю базу: демо-данные загрузятся заново"; rm -rf backend/data ;;
    --build) echo "-> Собираю фронтенд"; (cd frontend && npm ci && npm run build) ;;
    -h|--help) sed -n '2,5p' "$0"; exit 0 ;;
    *) echo "Неизвестный параметр: $arg"; exit 1 ;;
  esac
done

PY=""
for c in python3.13 python3.12 python3.11 python3 python; do
  if command -v "$c" >/dev/null 2>&1 && "$c" -c 'import sys; sys.exit(sys.version_info < (3, 11))' 2>/dev/null; then PY="$c"; break; fi
done
[ -n "$PY" ] || { echo "Нужен Python 3.11 или новее: https://www.python.org/downloads/"; exit 1; }

if [ ! -x .venv/bin/python ]; then
  echo "-> Создаю виртуальное окружение .venv ($("$PY" --version))"
  "$PY" -m venv .venv
fi
STAMP=.venv/.deps-installed
if [ ! -f "$STAMP" ] || [ backend/requirements.txt -nt "$STAMP" ] || [ backend/requirements-dev.txt -nt "$STAMP" ]; then
  echo "-> Устанавливаю зависимости"
  .venv/bin/python -m pip install -q --upgrade pip
  .venv/bin/python -m pip install -q -r backend/requirements-dev.txt
  touch "$STAMP"
fi

[ -f backend/app/web/index.html ] || echo "! Фронтенд не собран: запустите с --build (нужен Node.js)"

echo "-> Демо-сайт с виджетом: http://localhost:$PORT/demo/   Админка: http://localhost:$PORT/admin (admin / admin123). Остановить: Ctrl+C"
cd backend
exec ../.venv/bin/python -m uvicorn app.main:app --host "${HOST:-127.0.0.1}" --port "$PORT"
