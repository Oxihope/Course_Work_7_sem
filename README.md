# DocForge

**DocForge** — интеллектуальная система автоматической генерации и актуализации технической документации REST API.

Система анализирует исходный код Python/FastAPI, извлекает эндпоинты, параметры и Pydantic-модели, подбирает релевантные примеры документации через RAG, генерирует описания с помощью LLM и проверяет результат по декларативным правилам. При повторном запуске DocForge сравнивает структуру API с прошлой версией и перегенерирует только изменённые эндпоинты.

## Возможности

- разбор Python/FastAPI без запуска анализируемого кода (AST);
- извлечение эндпоинтов, path/query/header-параметров и Pydantic-моделей;
- RAG-поиск по эталонной документации (Chroma + multilingual embeddings);
- генерация документации через OpenAI-совместимый LLM API;
- символьная верификация: полнота параметров, поля моделей, примеры, запрещённые фразы;
- цикл «сгенерировать → проверить → исправить» с ограничением попыток;
- Markdown-документация и OpenAPI-спецификация;
- актуализация по `api_spec.json` и Git-коммитам;
- история запусков и отчёты по каждому запуску;
- Streamlit-панель с этапами, источниками RAG и замечаниями проверки;
- тесты на заглушке LLM и hashing-эмбеддингах (без сети и тяжёлых моделей).

## Архитектура

```
Streamlit UI
    │ HTTP
FastAPI
    │
Orchestrator
    ├── AST parser ──────────────► ApiSpec (эндпоинты + модели)
    ├── Retriever ──► Embeddings ──► Chroma
    ├── LLM provider (OpenAI-compatible / stub)
    ├── Verifier ──► Rule engine ──► knowledge/rules/*.yaml
    ├── Diff (actualization)
    └── Artifact store (Markdown / OpenAPI / JSON)
```

Подробнее о внутреннем устройстве:

- `app/services/parser/` — разбор кода;
- `app/services/rag/` — чанкинг, эмбеддинги, Chroma, поиск;
- `app/services/llm/` — провайдеры LLM и промпты;
- `app/services/verification/` — правила и проверка;
- `app/services/actualization/` — сравнение версий;
- `app/services/artifacts/` — сохранение результатов;
- `app/services/git_service.py` — read-only интеграция с Git;
- `app/services/orchestrator.py` — управление конвейером.

## Технологии

- Python 3.12 (Docker) / 3.11+ локально;
- FastAPI + Pydantic v2;
- `ast` для разбора кода;
- Chroma как встраиваемая векторная БД;
- `sentence-transformers` с multilingual-моделью для эмбеддингов;
- OpenAI-совместимый API как провайдер LLM;
- Streamlit для интерфейса;
- pytest для тестов;
- Docker / docker-compose для воспроизводимого запуска (необязательно).

---

## Быстрый старт через Docker

1. Установите Docker Desktop.
2. Скопируйте настройки:

```bash
cp .env.example .env
```

3. Откройте `.env` и укажите ключ OpenCode Go:

```env
DOCFORGE_LLM_PROVIDER=openai_compatible
DOCFORGE_LLM_BASE_URL=https://opencode.ai/inference/go/openai/v1
DOCFORGE_LLM_API_KEY=ваш-ключ
DOCFORGE_LLM_MODEL=gpt-5.6-luna
```

4. Запустите:

```bash
docker compose up --build
```

5. Откройте:

- UI: http://localhost:8501
- API: http://localhost:8000
- Swagger: http://localhost:8000/docs

6. На главной странице в блоке **«Шаг 1»** нажмите **«Индексировать документацию»**, затем в блоке **«Шаг 2»** укажите путь к репозиторию и нажмите **«Сгенерировать документацию»**.

> Docker — удобный способ запуска, но не часть архитектуры системы. В пояснительной записке его можно не упоминать.

### Запуск API и UI в двух отдельных окнах (Docker)

**Окно 1 — API:**
```bash
docker compose up --build api
```

**Окно 2 — UI:**
```bash
docker compose up --no-deps ui
```

`--no-deps` означает «не запускай зависимости повторно»: API уже работает в первом окне. UI обращается к нему по адресу `http://api:8000` внутри Docker-сети.

Остановить можно по `Ctrl+C` в каждом окне.

### Запуск API и UI в двух отдельных окнах (локально)

**Окно 1 — API:**
```bash
uvicorn app.main:app --reload --host 0.0.0.0 --port 8000
```

**Окно 2 — UI:**
```bash
streamlit run ui/streamlit_app.py
```

Для локального UI адрес API по умолчанию `http://localhost:8000`.

---

## Как пользоваться интерфейсом

1. **Настройки подключения** (свёрнутый блок сверху). Обычно менять не нужно. Для Docker адрес `http://api:8000`, для локального запуска — `http://localhost:8000`.
2. **Шаг 1. Примеры документации для RAG.** Укажите папку или файл с примерами (`.md`, `.txt`) и нажмите **«Индексировать документацию»**. Это нужно один раз перед первой генерацией. Без индексации LLM будет писать без примеров.
3. **Шаг 2. Проект и параметры.** Укажите папку с Python/FastAPI-кодом. `Top-K` — сколько примеров искать, `Повторных попыток` — сколько раз перегенерировать текст при ошибках проверки.
4. **Шаг 3. Сгенерировать документацию.** Запускает полный конвейер: разбор кода → RAG → LLM → проверка → сохранение.
5. **Результат** появляется ниже: таблица эндпоинтов, замечания проверки, источники RAG, кнопки скачивания Markdown/OpenAPI/структуры API.
6. **Актуализировать документацию** — отдельный блок. Сравнивает текущий код с прошлым запуском и перегенерирует только изменённое.
7. **История запусков** — список прошлых запусков; можно открыть отчёт без повторной генерации.
8. **Что означают статусы** — раскрывающаяся справка внизу страницы.

### Статусы

- **Сгенерировано** — текст прошёл проверку.
- **На ручную проверку** — остались ошибки после всех попыток; текст сохранён, но требует проверки человеком.
- **Ошибка** — LLM или пайплайн не смогли получить результат.
- **Без изменений** — при актуализации эндпоинт не менялся и скопирован из прошлого запуска.

---

## Локальный запуск без Docker

> Для локального запуска с Chroma рекомендуется Python 3.12: на Python 3.13 может не быть готового wheel для `chroma-hnswlib`. В Docker используется Python 3.12. Если локально доступен только Python 3.13, установите облегчённый набор `requirements-lite.txt` и переключитесь на `DOCFORGE_VECTOR_STORE=memory` и `DOCFORGE_EMBEDDING_PROVIDER=hashing` (режим без Chroma и тяжёлых моделей).

```bash
python -m venv .venv
# Windows:
.venv\Scripts\activate
# Linux/macOS:
# source .venv/bin/activate

pip install -r requirements.txt
cp .env.example .env
# отредактируйте .env
```

Если нужен режим без Chroma/тяжёлых моделей:

```bash
pip install -r requirements-lite.txt
# в .env:
# DOCFORGE_VECTOR_STORE=memory
# DOCFORGE_EMBEDDING_PROVIDER=hashing
```

Запуск API:

```bash
uvicorn app.main:app --reload --host 0.0.0.0 --port 8000
```

Запуск UI (в отдельном терминале):

```bash
streamlit run ui/streamlit_app.py
```

Индексация эталонной документации:

```bash
python -m scripts.ingest_docs knowledge/reference_docs
```

---

## Настройка LLM

### Основной вариант: OpenCode Go

```env
DOCFORGE_LLM_PROVIDER=openai_compatible
DOCFORGE_LLM_BASE_URL=https://opencode.ai/inference/go/openai/v1
DOCFORGE_LLM_API_KEY=...
DOCFORGE_LLM_MODEL=gpt-5.6-luna
```

> `deepseek-v4.1-flash` — reasoning-модель: при `max_tokens=1500` она может потратить весь лимит на рассуждения и вернуть пустой `content`. Если хотите использовать её, поставьте `DOCFORGE_LLM_MAX_TOKENS=4000` или больше. По умолчанию выбрана `gpt-5.6-luna` с лимитом 2000 токенов.

Проверка доступных моделей:

```bash
curl https://opencode.ai/inference/go/v1/models \
  -H "Authorization: Bearer $DOCFORGE_LLM_API_KEY"
```

Если endpoint не отвечает, попробуйте альтернативный base URL:

```env
DOCFORGE_LLM_BASE_URL=https://opencode.ai/zen/go/v1
```

### Резервный вариант: Ollama на ноутбуке друга

1. Установите [Ollama](https://ollama.com/).
2. Скачайте небольшую модель (для 4 ГБ видеопамяти):

```bash
ollama pull qwen2.5:3b
```

3. Укажите в `.env`:

```env
DOCFORGE_LLM_PROVIDER=openai_compatible
DOCFORGE_LLM_BASE_URL=http://localhost:11434/v1
DOCFORGE_LLM_API_KEY=ollama
DOCFORGE_LLM_MODEL=qwen2.5:3b
```

Если API запущен в Docker, а Ollama — на хосте:

```env
DOCFORGE_LLM_BASE_URL=http://host.docker.internal:11434/v1
```

На Linux может потребоваться добавить в `docker-compose.yml`:

```yaml
extra_hosts:
  - "host.docker.internal:host-gateway"
```

### Полностью офлайн режим (заглушка)

Если нет ни интернета, ни ключа, ни Ollama:

```env
DOCFORGE_LLM_PROVIDER=stub
```

Заглушка не вызывает сеть и собирает документацию по шаблону из структуры эндпоинта. Это удобно для тестов и аварийной демонстрации, но качество текста ниже, чем у реальной LLM.

---

## Эмбеддинги и векторная база

По умолчанию используется локальная multilingual-модель:

```env
DOCFORGE_EMBEDDING_PROVIDER=sentence_transformers
DOCFORGE_EMBEDDING_MODEL=sentence-transformers/paraphrase-multilingual-MiniLM-L12-v2
DOCFORGE_VECTOR_STORE=chroma
```

Модель скачивается один раз (~500 МБ) и работает локально. Для тестов и слабых машин можно переключиться на детерминированные hashing-эмбеддинги и in-memory хранилище:

```env
DOCFORGE_EMBEDDING_PROVIDER=hashing
DOCFORGE_VECTOR_STORE=memory
```

---

## Как пользоваться интерфейсом

1. **Шаг 1. Примеры документации для RAG (необязательно).**
   Это примеры хорошей документации, по которым LLM будет писать в похожем стиле. Укажите папку или `.md`-файл и нажмите **«Подготовить примеры»**. Достаточно один раз; при повторном нажатии индекс пересоздаётся.
2. **Шаг 2. Код проекта.**
   Укажите папку с Python/FastAPI-кодом (например, `examples/sample_api`) и нажмите **«Сгенерировать документацию»**. Система найдёт эндпоинты, подберёт примеры, сгенерирует текст и проверит его.
3. **Результат.**
   Ниже появятся метрики, таблица эндпоинтов, замечания проверки, использованные примеры RAG и кнопки скачивания Markdown / OpenAPI / структуры API.
4. **Обновить существующую.**
   Выберите прошлый запуск и нажмите **«Обновить документацию»**. Система сравнит структуру API и перегенерирует только добавленные и изменённые эндпоинты.
5. **История запусков.**
   Таблица всех запусков с путём к репозиторию, commit, статусом и количеством ошибок. Можно открыть отчёт любого запуска.

**Дополнительные настройки** (в свёрнутом блоке):

- **Top-K** — сколько примеров из RAG подставлять в запрос к LLM;
- **Повторные попытки** — сколько раз исправлять текст, если проверка нашла ошибки.

## Использование API

По умолчанию DocForge разрешает анализировать только пути внутри `examples/` (настройка `DOCFORGE_ALLOWED_SOURCE_ROOT`). Чтобы проанализировать свой репозиторий, положите его в `examples/` или измените `DOCFORGE_ALLOWED_SOURCE_ROOT` в `.env` и перезапустите API.

Генерация:

```bash
curl -X POST http://localhost:8000/api/v1/generate \
  -H "Content-Type: application/json" \
  -d '{"source_path": "examples/sample_api", "top_k": 3, "max_retries": 2}'
```

Актуализация:

```bash
curl -X POST http://localhost:8000/api/v1/actualize \
  -H "Content-Type: application/json" \
  -d '{"source_path": "examples/sample_api", "previous_run_id": "20261128_120000_ab12cd"}'
```

История:

```bash
curl http://localhost:8000/api/v1/runs
```

Скачивание результатов:

```bash
curl -O http://localhost:8000/api/v1/runs/<run_id>/markdown
curl -O http://localhost:8000/api/v1/runs/<run_id>/openapi
```

---

## Какие файлы анализируются

- **Генерация документации:** только `.py`-файлы. Парсер ищет функции с декораторами FastAPI (`@app.get`, `@router.post` и т.п.). Markdown, README и прочие файлы при генерации не анализируются. Служебные каталоги (`.git`, `.venv`, `venv`, `__pycache__`, `node_modules`, `storage`) пропускаются.
- **RAG-контекст:** только явно указанная папка или файл (по умолчанию `knowledge/reference_docs`). Поддерживаются `.md`, `.markdown`, `.txt`. Система не угадывает, какие из тысяч файлов репозитория являются документацией: источник контекста задаётся пользователем.

То есть «источник истины» для эндпоинтов — код, а существующая документация используется только как контекст для стиля и примеров.

## Кэш модели эмбеддингов

Модель `sentence-transformers/paraphrase-multilingual-MiniLM-L12-v2` скачивается один раз и кэшируется. В Docker кэш вынесен в `storage/huggingface`, поэтому он не теряется при пересоздании контейнера.

Предварительно скачать модель в кэш:

```bash
docker compose run --rm api python -c "from huggingface_hub import snapshot_download; snapshot_download('sentence-transformers/paraphrase-multilingual-MiniLM-L12-v2')"
```

Если модель уже скачана в старый контейнер, её можно вытащить в `storage`:

```bash
docker cp code-api-1:/root/.cache/huggingface ./storage/
```

После этого пересоздайте API:

```bash
docker compose up -d --force-recreate api
```

Для локального запуска без Docker можно указать кэш вручную:

```env
HF_HOME=storage/huggingface
```

После того как модель уже лежит в кэше, можно запретить сетевые обращения:

```env
HF_HUB_OFFLINE=1
TRANSFORMERS_OFFLINE=1
```

Это удобно для запуска на ноутбуке без интернета, если папка `storage/huggingface` уже скопирована.

## Git-интеграция

DocForge работает с локальным Git-репозиторием **только на чтение**:

- читает текущий commit и ветку;
- сохраняет commit в `run.json` и `api_spec.json`;
- при актуализации может получить список изменённых файлов через `git diff --name-only`.

Система **не делает** `commit`, `push` и не создаёт pull request. После генерации пользователь просматривает документацию, при необходимости правит её и оформляет pull request.

Демонстрационная папка `examples/sample_api` не является отдельным Git-репозиторием. Если инициализировать Git в корне проекта (`git init`), DocForge увидит коммит и для вложенной папки. Иначе в отчёте будет предупреждение, но генерация всё равно выполнится.

---

## Результаты запуска

```
storage/artifacts/<run_id>/
  api_spec.json      # структура API
  openapi.json       # OpenAPI 3.0
  api.md             # общая документация
  docs/              # по одному Markdown-файлу на эндпоинт
  report.json        # отчёт о генерации и проверке
  run.json           # метаданные запуска
storage/artifacts/latest.json
storage/chroma/      # векторная база
```

---

## Тесты

```bash
pip install -r requirements-dev.txt
pytest -q
```

Тесты не требуют интернета, ключей, Chroma и sentence-transformers: используются `stub`-LLM, hashing-эмбеддинги и in-memory векторное хранилище.

Покрыты:

- AST-парсер (эндпоинты, параметры, модели, router prefix);
- правила проверки;
- чанкинг;
- diff;
- оркестратор (генерация, повторные попытки, актуализация);
- FastAPI endpoints.

---

## Структура проекта

```
code/
  app/
    api/                  # HTTP-точки входа
    core/                 # настройки, DI, логирование
    models/               # доменные модели и отчёты
    services/
      parser/             # AST-разбор
      rag/                # чанкинг, эмбеддинги, Chroma, поиск
      llm/                # провайдеры LLM и промпты
      verification/       # правила и проверка
      actualization/      # diff
      artifacts/          # сохранение результатов, OpenAPI
      git_service.py      # read-only Git
      orchestrator.py     # конвейер
  knowledge/
    ontology/             # JSON-онтология API
    rules/                # YAML-правила проверки
    prompts/              # промпты LLM
    reference_docs/       # эталонная документация для RAG
  examples/
    sample_api/           # демо-проект
    inventory_api/        # второй демо-проект для истории
  ui/streamlit_app.py
  tests/
  scripts/ingest_docs.py
  storage/                # результаты (gitignore)
  Dockerfile
  docker-compose.yml
  requirements.txt
  .env.example
  README.md
```

---

## Частые проблемы

- **401 / 403 от LLM** — проверьте `DOCFORGE_LLM_API_KEY` и баланс/лимиты провайдера.
- **404 от LLM** — проверьте `DOCFORGE_LLM_BASE_URL` (для OpenCode Go: `https://opencode.ai/inference/go/openai/v1`) и `DOCFORGE_LLM_MODEL`.
- **Долгая первая генерация** — скачивается модель эмбеддингов (~500 МБ) или используются большие чанки; уменьшите `DOCFORGE_TOP_K`.
- **`chroma-hnswlib` не собирается** — используйте Docker (Python 3.12) или `requirements-lite.txt` с `DOCFORGE_VECTOR_STORE=memory`.
- **API недоступен в UI** — проверьте, что `uvicorn` запущен. Адрес API задаётся переменной `DOCFORGE_API_URL` (по умолчанию `http://localhost:8000`; в Docker Compose — `http://api:8000`).

## Ограничения

- поддерживается только Python/FastAPI;
- парсер понимает `APIRouter(prefix=...)` и типовой `include_router(module.router, prefix=...)`, но не гарантирует разбор динамически вычисляемых префиксов и нестандартных схем маршрутизации;- рассматривается только документация REST API (эндпоинты, параметры, модели);
- нет авторизации и многопользовательского режима;
- актуализация запускается вручную через UI, а не по вебхуку;
- OpenAPI генерируется в базовом виде (без всех возможных JSON Schema-конструкций);
- Git используется только для чтения;
- качество текста зависит от выбранной LLM.

Направления развития: другие языки и фреймворки, пользовательские руководства, CI/CD-интеграция, создание pull request, фоновый режим наблюдения за репозиторием, более полный OpenAPI.
