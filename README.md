# DocForge

**DocForge** — гибридная интеллектуальная система автоматической генерации и актуализации технической документации REST API.

Система читает исходный код Python/FastAPI, извлекает эндпоинты, параметры и Pydantic-модели, подбирает похожие примеры документации через RAG, генерирует описания с помощью языковой модели и проверяет результат по декларативным правилам. При повторном запуске DocForge сравнивает структуру API с предыдущей версией и перегенерирует только новые и изменённые эндпоинты.

## Что реализовано

- разбор Python/FastAPI без запуска анализируемого кода;
- извлечение эндпоинтов, path/query/header-параметров, моделей Pydantic и SQLModel;
- учёт префиксов `APIRouter` и `include_router`;
- RAG-поиск по эталонной документации: Chroma + локальные multilingual-эмбеддинги;
- генерация через OpenAI-совместимый API;
- символьная верификация: метод и путь, параметры, поля моделей, примеры, запрещённые фразы;
- цикл «сгенерировать → проверить → исправить» с ограничением числа попыток;
- Markdown-документация и OpenAPI-спецификация;
- актуализация по `api_spec.json` и данным Git;
- история запусков и отчёты;
- Streamlit-интерфейс с этапами работы, статусами, замечаниями и источниками RAG;
- Docker Compose для воспроизводимого запуска всей системы;
- тесты без сети и внешних ключей: `StubLLM`, простые хешированные представления и векторное хранилище в памяти.

## Архитектура

```text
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

Основные модули:

- `app/services/parser/` — разбор кода;
- `app/services/rag/` — разбиение документов, эмбеддинги, Chroma, поиск;
- `app/services/llm/` — провайдеры LLM и промпты;
- `app/services/verification/` — правила и проверка;
- `app/services/actualization/` — сравнение версий;
- `app/services/artifacts/` — сохранение результатов;
- `app/services/git_service.py` — чтение Git без изменения репозитория;
- `app/services/orchestrator.py` — управление общим процессом.

## Требования

Для обычного запуска нужны:

- **Docker Desktop** с поддержкой `docker compose`;
- ключ доступа к LLM-провайдеру (по умолчанию — OpenCode Go);
- свободное место для образа и кэша модели эмбеддингов (около 1–2 ГБ).

Docker является основным способом запуска. Он нужен, потому что Chroma и `sentence-transformers` требуют Python 3.12 и тяжёлых зависимостей; контейнер избавляет от ручной настройки окружения.

Локальный запуск без Docker возможен для разработки, но не является основным сценарием.

---

## Быстрый старт через Docker

### 1. Клонировать репозиторий

```bash
git clone https://github.com/Oxihope/Course_Work_7_sem.git
cd Course_Work_7_sem
```

### 2. Создать `.env`

Windows:

```powershell
copy .env.example .env
notepad .env
```

Linux/macOS:

```bash
cp .env.example .env
nano .env
```

Минимально нужно указать ключ OpenCode Go:

```env
DOCFORGE_LLM_PROVIDER=openai_compatible
DOCFORGE_LLM_BASE_URL=https://opencode.ai/inference/go/openai/v1
DOCFORGE_LLM_API_KEY=ваш-ключ
DOCFORGE_LLM_MODEL=gpt-5.6-luna
```

Файл `.env` не попадает в Git.

### 3. Запустить систему

Убедитесь, что Docker Desktop запущен, затем выполните:

```bash
docker compose up --build
```

Для запуска в фоне:

```bash
docker compose up --build -d
```

### 4. Открыть интерфейс

- UI: http://localhost:8501
- API: http://localhost:8000
- Swagger: http://localhost:8000/docs

### 5. Первый запуск в интерфейсе

1. Откройте вкладку **«Генерация»**.
2. В блоке **«Шаг 1»** проверьте путь к эталонной документации и нажмите **«Индексировать документацию»**.
3. В блоке **«Шаг 2»** выберите папку с Python/FastAPI-кодом.
4. В блоке **«Шаг 3»** нажмите **«Сгенерировать документацию»**.
5. После завершения скачайте Markdown, OpenAPI или структуру API.

---

## Обновлённый интерфейс

Интерфейс реализован на Streamlit и работает как тонкий клиент API: он не выполняет разбор кода и не вызывает LLM напрямую, а передаёт параметры в FastAPI.

### Боковая панель

В боковой панели доступны:

- адрес API;
- состояние подключения;
- текущая LLM, модель эмбеддингов и векторное хранилище;
- количество фрагментов RAG и загруженных правил;
- `Top-K` — сколько фрагментов документации передавать в LLM;
- число повторных попыток при ошибках проверки.

### Вкладка «Генерация»

Состоит из трёх шагов:

1. **Примеры документации для RAG.** Укажите папку или файл с примерами `.md`, `.markdown` или `.txt` и запустите индексацию. Обычно достаточно выполнить один раз.
2. **Проект.** Выберите каталог из списка доступных папок. Список формируется внутри `examples`, поэтому вручную вводить путь обычно не требуется.
3. **Генерация.** Запускает полный процесс: разбор AST → поиск в RAG → вызов LLM → проверка → сохранение артефактов.

После завершения отображаются:

- общее число эндпоинтов;
- сгенерированные;
- требующие ручной проверки;
- ошибочные;
- неизменённые;
- время выполнения и Git-коммит.

Для каждого эндпоинта доступна карточка с текстом, замечаниями верификатора и источниками RAG.

### Вкладка «Актуализация»

Позволяет выбрать предыдущий запуск и сравнить его с текущим кодом. Показываются:

- добавленные эндпоинты;
- изменённые;
- удалённые;
- неизменённые.

Для изменённых эндпоинтов можно раскрыть детали: например, добавленный параметр или изменённый тип.

### Вкладка «История»

Показывает таблицу запусков: идентификатор, операцию, путь к репозиторию, Git-коммит, время, количество эндпоинтов и статусы. Любой прошлый отчёт можно загрузить без повторной генерации.

### Статусы

- **Сгенерировано** — текст прошёл проверку.
- **На ручную проверку** — после всех попыток остались ошибки; текст сохранён, но требует проверки человеком.
- **Ошибка** — LLM или другой компонент не смог получить результат.
- **Без изменений** — при актуализации эндпоинт не менялся и скопирован из прошлого запуска.

---

## Настройка LLM

### Основной вариант: OpenCode Go

```env
DOCFORGE_LLM_PROVIDER=openai_compatible
DOCFORGE_LLM_BASE_URL=https://opencode.ai/inference/go/openai/v1
DOCFORGE_LLM_API_KEY=...
DOCFORGE_LLM_MODEL=gpt-5.6-luna
```

По умолчанию используется `gpt-5.6-luna` с лимитом 2000 токенов. Для моделей, которые сначала строят длинную цепочку рассуждений, лимит нужно увеличить, иначе ответ может оказаться пустым.

Проверка доступных моделей:

```bash
curl https://opencode.ai/inference/go/v1/models \
  -H "Authorization: Bearer $DOCFORGE_LLM_API_KEY"
```

Если основной адрес не отвечает, можно попробовать:

```env
DOCFORGE_LLM_BASE_URL=https://opencode.ai/zen/go/v1
```

### Локальная модель через Ollama

1. Установите [Ollama](https://ollama.com/).
2. Скачайте модель:

```bash
ollama pull qwen2.5:3b
```

3. Укажите в `.env`:

```env
DOCFORGE_LLM_PROVIDER=openai_compatible
DOCFORGE_LLM_BASE_URL=http://host.docker.internal:11434/v1
DOCFORGE_LLM_API_KEY=ollama
DOCFORGE_LLM_MODEL=qwen2.5:3b
```

`host.docker.internal` используется, если API работает в Docker, а Ollama — на хосте. В Linux может потребоваться добавить в `docker-compose.yml`:

```yaml
extra_hosts:
  - "host.docker.internal:host-gateway"
```

### Режим без сети

```env
DOCFORGE_LLM_PROVIDER=stub
```

Заглушка не вызывает сеть и собирает документацию по шаблону. Она подходит для тестов и аварийной демонстрации, но качество текста ниже, чем у реальной модели.

---

## Эмбеддинги и Chroma

По умолчанию используется локальная multilingual-модель:

```env
DOCFORGE_EMBEDDING_PROVIDER=sentence_transformers
DOCFORGE_EMBEDDING_MODEL=sentence-transformers/paraphrase-multilingual-MiniLM-L12-v2
DOCFORGE_VECTOR_STORE=chroma
```

Модель скачивается один раз (около 500 МБ) и работает локально. В Docker кэш размещается в `storage/huggingface`, поэтому не теряется при пересборке контейнера.

Для тестов и слабых машин можно использовать облегчённый режим:

```env
DOCFORGE_EMBEDDING_PROVIDER=hashing
DOCFORGE_VECTOR_STORE=memory
```

---

## Docker: полезные команды

Запуск в фоне:

```bash
docker compose up --build -d
```

Просмотр логов API:

```bash
docker compose logs -f api
```

Просмотр логов интерфейса:

```bash
docker compose logs -f ui
```

Остановка:

```bash
docker compose down
```

Пересборка после изменения кода:

```bash
docker compose up --build
```

Запуск только API:

```bash
docker compose up --build api
```

Запуск только UI, если API уже работает:

```bash
docker compose up --no-deps ui
```

---

## Использование API

По умолчанию DocForge разрешает анализировать только пути внутри `examples/`. Чтобы использовать свой репозиторий, положите его в `examples/` или измените `DOCFORGE_ALLOWED_SOURCE_ROOT` в `.env` и перезапустите API.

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

- **Генерация документации:** только `.py`-файлы. Парсер ищет функции с декораторами FastAPI (`@app.get`, `@router.post` и т.п.). Markdown, README и прочие файлы при генерации не анализируются.
- **RAG-контекст:** только явно указанная папка или файл (по умолчанию `knowledge/reference_docs`). Поддерживаются `.md`, `.markdown`, `.txt`.
- Служебные каталоги `.git`, `.venv`, `venv`, `__pycache__`, `node_modules`, `storage` пропускаются.

Источник истины для эндпоинтов — код, а существующая документация используется как контекст для стиля и примеров.

---

## Структура проекта

```text
.
├── app/
│   ├── api/                  # HTTP-точки входа
│   ├── core/                 # настройки, зависимости, логирование
│   ├── models/               # доменные модели и отчёты
│   └── services/
│       ├── parser/           # AST-разбор
│       ├── rag/              # разбиение, эмбеддинги, Chroma, поиск
│       ├── llm/              # провайдеры LLM и промпты
│       ├── verification/     # правила и проверка
│       ├── actualization/    # сравнение версий
│       ├── artifacts/        # Markdown, OpenAPI, отчёты
│       ├── git_service.py    # чтение Git
│       └── orchestrator.py   # общий процесс
├── knowledge/
│   ├── ontology/             # онтология API
│   ├── rules/                # правила проверки
│   ├── prompts/              # промпты
│   └── reference_docs/       # эталонная документация для RAG
├── examples/
│   ├── sample_api/           # демонстрационный проект
│   └── inventory_api/        # второй демонстрационный проект
├── ui/streamlit_app.py
├── tests/
├── scripts/ingest_docs.py
├── storage/                  # результаты, не коммитится
├── Dockerfile
├── docker-compose.yml
├── requirements.txt
├── .env.example
└── README.md
```

---

## Тесты

Тесты выполняются локально в виртуальном окружении:

```bash
python -m venv .venv
.venv\Scripts\activate
pip install -r requirements-dev.txt
pytest -q
```

Для Linux/macOS активация окружения:

```bash
source .venv/bin/activate
```

Тесты не требуют интернета, ключей, Chroma и `sentence-transformers`: используются заглушка LLM, простые хешированные представления и векторное хранилище в памяти.

Покрыты:

- AST-парсер;
- правила проверки;
- разбиение документов;
- сравнение версий;
- оркестратор;
- HTTP-API.

---

## Git-интеграция

DocForge работает с локальным Git-репозиторием только на чтение:

- читает текущий коммит и ветку;
- сохраняет коммит в `run.json` и `api_spec.json`;
- при актуализации может получить список изменённых файлов.

Система не делает `commit`, `push` и не создаёт pull request.

---

## Ограничения

- поддерживается только Python/FastAPI;
- парсер понимает типовые `APIRouter(prefix=...)` и `include_router`, но не гарантирует разбор динамически вычисляемых префиксов;
- рассматривается только документация REST API;
- нет авторизации и многопользовательского режима;
- актуализация запускается вручную, а не по вебхуку;
- OpenAPI генерируется в базовом виде;
- Git используется только для чтения;
- качество текста зависит от выбранной LLM.

Направления развития: другие языки и фреймворки, CI/CD, автоматическая актуализация по событиям Git, формирование pull request, фоновая очередь заданий и более полная OpenAPI-спецификация.

---

## Частые проблемы

- **401/403 от LLM** — проверьте `DOCFORGE_LLM_API_KEY`.
- **404 от LLM** — проверьте `DOCFORGE_LLM_BASE_URL` и `DOCFORGE_LLM_MODEL`.
- **Долгая первая генерация** — скачивается модель эмбеддингов; уменьшите `Top-K`.
- **API недоступен в UI** — проверьте, что контейнер `api` запущен. В Docker UI обращается к `http://api:8000`.
- **Порт занят** — измените порт в `docker-compose.yml`.
- **Модель возвращает пустой ответ** — увеличьте `DOCFORGE_LLM_MAX_TOKENS`.
