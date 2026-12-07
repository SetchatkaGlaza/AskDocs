@echo off
chcp 65001 >nul
rem Запуск AskDocs на Windows: двойной клик по файлу.
rem   run.bat --reset   заново загрузить демо-данные
rem   run.bat --build   пересобрать фронтенд (нужен Node.js 20+)
setlocal
cd /d "%~dp0.."
if "%PORT%"=="" set PORT=8040

:args
if "%~1"=="" goto afterargs
if /i "%~1"=="--reset" (echo Удаляю базу: демо-данные загрузятся заново & if exist backend\data rmdir /s /q backend\data)
if /i "%~1"=="--build" (pushd frontend & call npm ci & call npm run build & popd)
shift
goto args
:afterargs

where py >nul 2>nul && (set PY=py -3) || (set PY=python)
%PY% -c "import sys; sys.exit(sys.version_info < (3, 11))" 2>nul
if errorlevel 1 (
  echo Нужен Python 3.11 или новее: https://www.python.org/downloads/
  echo При установке отметьте галочку "Add python.exe to PATH".
  pause & exit /b 1
)

if not exist .venv\Scripts\python.exe (
  echo Создаю виртуальное окружение .venv
  %PY% -m venv .venv || (pause & exit /b 1)
)
if not exist .venv\.deps-installed (
  echo Устанавливаю зависимости, это займёт пару минут
  .venv\Scripts\python -m pip install -q --upgrade pip
  .venv\Scripts\python -m pip install -q -r backend\requirements-dev.txt || (pause & exit /b 1)
  echo ok> .venv\.deps-installed
)

echo.
echo Демо-сайт с виджетом: http://localhost:%PORT%/demo/
echo Админка:     http://localhost:%PORT%/admin   логин admin, пароль admin123
echo Остановить: Ctrl+C или закрыть это окно
start "" /b cmd /c "timeout /t 4 /nobreak >nul & start http://localhost:%PORT%"
cd backend
..\.venv\Scripts\python -m uvicorn app.main:app --host 127.0.0.1 --port %PORT%
pause
