@echo off
chcp 65001 >nul
rem Автотесты: pytest (документы, поиск, защита, чат, API) и vitest (форматирование, markdown, SSE).
setlocal
cd /d "%~dp0.."
where py >nul 2>nul && (set PY=py -3) || (set PY=python)
if not exist .venv\Scripts\python.exe %PY% -m venv .venv
.venv\Scripts\python -m pip install -q -r backend\requirements-dev.txt || (pause & exit /b 1)
pushd backend
..\.venv\Scripts\python -m pytest -q
popd
where npm >nul 2>nul && (pushd frontend & (if not exist node_modules call npm ci) & call npm test & popd) || echo Node.js не найден: тесты фронтенда пропущены
pause
