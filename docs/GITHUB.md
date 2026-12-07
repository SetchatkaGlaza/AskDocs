# Публикация на GitHub

Репозиторий: **github.com/SetchatkaGlaza/askdocs**. Если его ещё нет, создайте пустой: github.com → **New repository** → имя `askdocs`, **Public**, без README, .gitignore и лицензии (они уже есть в проекте) → **Create repository**.

## 1. Залить код (Git Bash)

1. Распакуйте архив `B1_AskDocs.zip`, например в `C:\Projects`. Получится папка `C:\Projects\askdocs`.
2. Откройте папку `askdocs`, кликните правой кнопкой по пустому месту → **Open Git Bash here**.
3. Вставьте команды по одной (вставка в Git Bash: `Shift + Insert`):

```bash
git init
git add .
git update-index --chmod=+x scripts/run.sh scripts/test.sh
git commit -m "AskDocs: ИИ-консультант для сайта по документам компании"
git branch -M main
git remote add origin https://github.com/SetchatkaGlaza/askdocs.git
git push -u origin main
```

Строка с `--chmod=+x` нужна, чтобы на Linux и macOS скрипты запускались без лишних команд.

Если Git попросит войти, откроется окно браузера: нажмите **Sign in with your browser** и подтвердите.

Проверка: откройте страницу репозитория. Должен показаться README с картинками. Через 2-3 минуты во вкладке **Actions** появится зелёная галочка: это прошли автотесты.

Дальнейшие правки заливаются тремя командами:

```bash
git add .
git commit -m "что поменяли"
git push
```

## 2. Оформить страницу репозитория

**Описание и темы.** На странице репозитория справа, у блока **About**, нажмите шестерёнку и заполните:

- **Description:**
  ```text
  ИИ-консультант для сайта по документам компании (RAG): отвечает по PDF, DOCX, XLSX и страницам сайта, показывает источник, при отсутствии ответа зовёт менеджера, заявки в Telegram. Polza AI, гибридный поиск, защита от инъекций и перерасхода. FastAPI + React.
  ```
- **Topics** (вводите по одной, после каждой Enter):
  ```text
  rag chatbot ai-assistant llm embeddings semantic-search bm25 function-calling chat-widget lead-generation fastapi react typescript sse sqlalchemy docker python
  ```
- Галочки **Releases**, **Packages** и **Deployments** можно снять.
- **Save changes**.

**Картинка для ссылок.** Когда ссылку на репозиторий отправляют в Telegram или ВК, показывается превью. Чтобы там была красивая картинка:
**Settings** (вкладка вверху репозитория) → блок **Social preview** → **Edit** → **Upload an image** → выберите `docs/github/social-preview.jpg`.

**Закрепить в профиле.** Откройте свой профиль github.com/SetchatkaGlaza → **Customize your pins** → отметьте `askdocs` → **Save pins**.

## 3. Что не попадёт в репозиторий

Файл `.gitignore` уже настроен: не заливаются `.env` (там ключ Polza, пароль админки и токен бота), `.venv`, `node_modules`, база и загруженные документы в `backend/data/`, архивы `*.zip`. В репозиторий кладётся только образец `.env.example`.

Собранный фронтенд `backend/app/web` в репозиторий **попадает** специально: так проект запускается из скачанного ZIP без Node.js.

## 4. Автотесты на GitHub (CI)

Файл `.github/workflows/ci.yml` запускается сам при каждом `git push`:

- тесты бэкенда на SQLite и на PostgreSQL 17;
- тесты фронтенда, проверка типов и сборка админки и виджета на Node 22.

Ключ Polza для CI не нужен: в тестах модель подменяется.

Значок статуса уже стоит в README под заголовком.

## 5. Если захотите живое демо

Проекту нужен Python-сервер, поэтому GitHub Pages не подойдёт. Подойдёт любой VPS или хостинг с Docker: `docker compose up -d --build`, затем в `.env` укажите `PUBLIC_URL=https://ваш-домен`, смените `ADMIN_PASSWORD` и поставьте HTTPS через nginx или Caddy. Для публичного демо оставьте `DEMO_RESET=1`, чтобы данные можно было вернуть кнопкой, а на сайте клиента поставьте `DEMO_RESET=0` и `SEED_DEMO=0`.
