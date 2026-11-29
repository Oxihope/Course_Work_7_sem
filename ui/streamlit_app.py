"""Streamlit UI for DocForge.

The page is intentionally linear: settings -> reference docs -> project ->
generation -> result. This makes the workflow obvious for a first-time user.
"""

from __future__ import annotations

import os
from typing import Any

import httpx
import streamlit as st

DEFAULT_API = os.getenv("DOCFORGE_API_URL", "http://localhost:8000")

st.set_page_config(
    page_title="DocForge",
    page_icon="📄",
    layout="wide",
    initial_sidebar_state="collapsed",
)

for key, default in (
    ("last_report", None),
    ("last_markdown", None),
    ("last_openapi", None),
    ("ingest_message", None),
    ("source_path", "examples/sample_api"),
):
    if key not in st.session_state:
        st.session_state[key] = default


def api_request(
    base_url: str,
    method: str,
    path: str,
    payload: dict[str, Any] | None = None,
    timeout: float = 600.0,
) -> httpx.Response | None:
    try:
        with httpx.Client(timeout=timeout) as client:
            response = client.request(method, f"{base_url.rstrip('/')}{path}", json=payload)
        response.raise_for_status()
        return response
    except httpx.HTTPStatusError as exc:
        st.error(f"Ошибка API ({exc.response.status_code}): {exc.response.text}")
    except httpx.RequestError as exc:
        st.error(f"Не удалось подключиться к API: {exc}")
    return None


def load_health(base_url: str) -> dict[str, Any] | None:
    response = api_request(base_url, "GET", "/api/v1/health", timeout=15)
    return response.json() if response is not None else None


def load_runs(base_url: str) -> list[dict[str, Any]]:
    response = api_request(base_url, "GET", "/api/v1/runs", timeout=30)
    return response.json() if response is not None else []


def load_directories(base_url: str) -> list[str]:
    response = api_request(base_url, "GET", "/api/v1/directories", timeout=30)
    if response is None:
        return []
    payload = response.json()
    return list(payload.get("directories") or [])


def render_downloads(report: dict[str, Any], base_url: str, key_prefix: str) -> None:
    run_id = report["run_id"]
    columns = st.columns(3)

    markdown = api_request(base_url, "GET", f"/api/v1/runs/{run_id}/markdown", timeout=60)
    if markdown is not None:
        columns[0].download_button(
            "Скачать Markdown",
            data=markdown.content,
            file_name=f"{run_id}.md",
            mime="text/markdown",
            use_container_width=True,
            key=f"{key_prefix}-markdown-{run_id}",
        )
        st.session_state.last_markdown = markdown.text

    openapi = api_request(base_url, "GET", f"/api/v1/runs/{run_id}/openapi", timeout=60)
    if openapi is not None:
        columns[1].download_button(
            "Скачать OpenAPI",
            data=openapi.content,
            file_name=f"{run_id}-openapi.json",
            mime="application/json",
            use_container_width=True,
            key=f"{key_prefix}-openapi-{run_id}",
        )
        st.session_state.last_openapi = openapi.text

    spec = api_request(base_url, "GET", f"/api/v1/runs/{run_id}/api-spec", timeout=60)
    if spec is not None:
        columns[2].download_button(
            "Скачать структуру API",
            data=spec.content,
            file_name=f"{run_id}-api-spec.json",
            mime="application/json",
            use_container_width=True,
            key=f"{key_prefix}-spec-{run_id}",
        )


def render_report(report: dict[str, Any], base_url: str) -> None:
    st.subheader(f"Результат запуска {report['run_id']}")
    cols = st.columns(5)
    cols[0].metric("Всего эндпоинтов", report.get("endpoints_total", 0))
    cols[1].metric("Сгенерировано", report.get("generated", 0))
    cols[2].metric("На ручную проверку", report.get("needs_review", 0))
    cols[3].metric("Ошибок", report.get("failed", 0))
    cols[4].metric("Без изменений", report.get("unchanged", 0))

    if report.get("git_commit"):
        st.caption(f"Git: {report.get('git_branch') or '—'} / {report['git_commit'][:12]}")
    if report.get("duration_sec") is not None:
        st.caption(f"Время выполнения: {report['duration_sec']} с")

    warnings = report.get("warnings", [])
    if warnings:
        with st.expander(f"Предупреждения парсера: {len(warnings)}"):
            for warning in warnings:
                st.write(f"- {warning}")

    results = report.get("endpoint_results", [])
    if results:
        st.markdown("#### Эндпоинты")
        st.dataframe(
            [
                {
                    "Эндпоинт": item["endpoint_id"],
                    "Статус": item["status"],
                    "Попыток": item.get("attempts", 0),
                    "Ошибок": sum(
                        1 for issue in item.get("issues", []) if issue.get("severity") == "error"
                    ),
                    "Предупреждений": sum(
                        1 for issue in item.get("issues", []) if issue.get("severity") == "warning"
                    ),
                }
                for item in results
            ],
            use_container_width=True,
            hide_index=True,
        )

        st.markdown("#### Подробности по эндпоинтам")
        for item in results:
            with st.expander(f"{item['endpoint_id']} — {item['status']}"):
                if item.get("error"):
                    st.error(item["error"])

                issues = item.get("issues", [])
                if issues:
                    st.markdown("**Замечания проверки**")
                    st.dataframe(
                        [
                            {
                                "Правило": issue.get("rule_id"),
                                "Уровень": issue.get("severity"),
                                "Сообщение": issue.get("message"),
                            }
                            for issue in issues
                        ],
                        use_container_width=True,
                        hide_index=True,
                    )
                else:
                    st.success("Замечаний нет.")

                sources = item.get("sources", [])
                if sources:
                    st.markdown("**Какие примеры документации использовала RAG**")
                    st.dataframe(
                        [
                            {
                                "Источник": source.get("source"),
                                "Раздел": source.get("heading"),
                                "Близость": source.get("score"),
                            }
                            for source in sources
                        ],
                        use_container_width=True,
                        hide_index=True,
                    )
                else:
                    st.caption("RAG не нашёл примеров. Сгенерируйте документацию без контекста или проиндексируйте эталонные документы.")

                if item.get("text"):
                    with st.expander("Посмотреть сгенерированный текст"):
                        st.markdown(item["text"])

    diff = report.get("diff")
    if diff:
        st.markdown("#### Что изменилось с прошлого запуска")
        for title, key in (("Добавлены", "added"), ("Изменены", "changed"), ("Удалены", "removed")):
            entries = diff.get(key, [])
            if entries:
                st.write(f"**{title}:** {', '.join(entry['endpoint_id'] for entry in entries)}")
                for entry in entries:
                    if entry.get("details"):
                        st.caption(f"{entry['endpoint_id']}: " + "; ".join(entry["details"]))

    if report.get("artifacts"):
        st.markdown("#### Скачать результат")
        render_downloads(report, base_url, key_prefix="main")

        if st.session_state.last_markdown:
            with st.expander("Предпросмотр Markdown"):
                st.markdown(st.session_state.last_markdown)
        if st.session_state.last_openapi:
            with st.expander("Предпросмотр OpenAPI"):
                st.code(st.session_state.last_openapi, language="json")


# ---------------------------------------------------------------------------
# Header
# ---------------------------------------------------------------------------

st.title("📄 DocForge")
st.markdown(
    "**Автоматическая генерация и актуализация документации для REST API на Python/FastAPI.**"
)
st.markdown(
    "DocForge читает код, находит эндпоинты, подбирает похожие примеры документации, "
    "генерирует описания с помощью LLM и проверяет результат по правилам."
)

st.info(
    "Порядок работы: **1)** проиндексировать примеры документации → **2)** указать проект "
    "и параметры → **3)** нажать «Сгенерировать документацию». "
    "Результат появится внизу страницы."
)

# ---------------------------------------------------------------------------
# Connection settings
# ---------------------------------------------------------------------------

with st.expander("⚙️ Настройки подключения к API", expanded=False):
    api_base_url = st.text_input(
        "Адрес API",
        value=DEFAULT_API,
        help="Для Docker: http://api:8000. Для локального запуска: http://localhost:8000.",
    )
    st.caption(
        "Менять нужно только если API запущен на другом адресе или порту. "
        "В Docker этот адрес уже настроен через переменную DOCFORGE_API_URL."
    )

health = load_health(api_base_url)
if health:
    st.success(f"API доступен: {health['app']} {health['version']}")
    st.caption(
        f"LLM: {health['llm_provider']} / {health['llm_model']} · "
        f"эмбеддинги: {health['embedding_provider']} · "
        f"хранилище: {health['vector_store']} · "
        f"фрагментов в RAG: {health['chunks']} · "
        f"правил проверки: {health['rules']}"
    )
else:
    st.error(
        "API недоступен. Запустите `uvicorn app.main:app --port 8000` "
        "или `docker compose up api`."
    )

# ---------------------------------------------------------------------------
# Step 1: reference docs
# ---------------------------------------------------------------------------

with st.container(border=True):
    st.subheader("Шаг 1. Примеры документации для RAG")
    st.markdown(
        "RAG ищет похожие примеры в **эталонной документации**. "
        "Без индексации LLM будет писать без примеров, и качество будет ниже. "
        "Индексацию достаточно выполнить один раз (или после изменения эталонных документов)."
    )
    st.caption(
        "Поддерживаются папки и файлы `.md`, `.markdown`, `.txt`. "
        "Можно указать папку из тестового репозитория, например "
        "`examples/full-stack-fastapi-template/backend/README.md`."
    )
    reference_docs_path = st.text_input(
        "Путь к эталонной документации",
        value="knowledge/reference_docs",
        help="Папка или файл с примерами документации. Отсюда RAG берёт контекст.",
    )
    if st.button("Индексировать документацию", use_container_width=True):
        with st.spinner("Читаем документы, режем на фрагменты и считаем эмбеддинги..."):
            response = api_request(
                api_base_url,
                "POST",
                "/api/v1/ingest",
                {"docs_path": reference_docs_path, "reset": True},
                timeout=600,
            )
        if response is not None:
            payload = response.json()
            st.session_state.ingest_message = (
                f"Готово: проиндексировано фрагментов — {payload['chunks']}."
            )
            st.rerun()

    if st.session_state.ingest_message:
        st.success(st.session_state.ingest_message)

# ---------------------------------------------------------------------------
# Step 2: project and parameters
# ---------------------------------------------------------------------------

with st.container(border=True):
    st.subheader("Шаг 2. Проект и параметры")
    st.markdown(
        "Укажите папку с Python-кодом FastAPI. DocForge **не запускает** этот код, "
        "а только читает `.py`-файлы и ищет декораторы маршрутов."
    )
    available_dirs = load_directories(api_base_url)
    current_source = st.session_state.get("source_path", "examples/sample_api")
    if available_dirs and current_source not in available_dirs:
        available_dirs = [current_source] + available_dirs

    with st.expander("📁 Выбрать папку с кодом", expanded=True):
        if available_dirs:
            selected = st.selectbox(
                "Доступные папки",
                available_dirs,
                index=available_dirs.index(current_source)
                if current_source in available_dirs
                else 0,
                help="Показаны только папки внутри разрешённого корня examples.",
            )
            if st.button("Выбрать эту папку", use_container_width=True):
                st.session_state.source_path = selected
                st.rerun()
        else:
            st.caption("Список папок недоступен. Введите путь вручную.")
            manual = st.text_input("Путь к папке", value=current_source)
            if manual != current_source:
                st.session_state.source_path = manual

    source_path = st.session_state.get("source_path", "examples/sample_api")
    st.markdown(f"**Выбранная папка:** `{source_path}`")
    st.caption(
        "Список показывает папки внутри `examples`. "
        "Если репозиторий лежит вне этой папки, измените `DOCFORGE_ALLOWED_SOURCE_ROOT` в `.env`."
    )

    col_top_k, col_retries = st.columns(2)
    with col_top_k:
        top_k = st.slider(
            "Сколько примеров искать (Top-K)",
            min_value=1,
            max_value=10,
            value=3,
            help="Сколько фрагментов эталонной документации передавать в LLM. Больше — больше контекста, но медленнее.",
        )
    with col_retries:
        max_retries = st.slider(
            "Повторных попыток",
            min_value=0,
            max_value=5,
            value=2,
            help="Сколько раз перегенерировать текст, если проверка нашла ошибки.",
        )

    st.caption(
        "Top-K = 3 и 2 повторные попытки — нормальный старт. "
        "Увеличивайте Top-K, если в документации много разных стилей."
    )

# ---------------------------------------------------------------------------
# Step 3: generation
# ---------------------------------------------------------------------------

with st.container(border=True):
    st.subheader("Шаг 3. Сгенерировать документацию")
    st.markdown(
        "Что произойдёт: DocForge разберёт код → найдёт эндпоинты → подберёт примеры через RAG → "
        "сгенерирует текст через LLM → проверит параметры, модели и примеры → сохранит Markdown и OpenAPI."
    )
    if health and health.get("chunks", 0) == 0:
        st.warning(
            "RAG-база пуста. Сначала выполните шаг 1 — «Индексировать документацию». "
            "Без этого LLM будет писать без примеров."
        )
    if health:
        st.caption(
            f"Текущая конфигурация: LLM {health['llm_provider']} / {health['llm_model']} · "
            f"RAG: {health['chunks']} фрагментов · правил проверки: {health['rules']}."
        )
    st.caption(
        "Ориентир по времени: 20–60 секунд на эндпоинт; для 20+ эндпоинтов генерация "
        "может занять несколько минут. Каждый эндпоинт проходит до нескольких попыток."
    )
    if st.button("Сгенерировать документацию", type="primary", use_container_width=True):
        with st.spinner("Разбираем код, ищем контекст, генерируем и проверяем..."):
            response = api_request(
                api_base_url,
                "POST",
                "/api/v1/generate",
                {
                    "source_path": source_path,
                    "top_k": top_k,
                    "max_retries": max_retries,
                },
            )
        if response is not None:
            report = response.json()
            st.session_state.last_report = report
            st.success(
                f"Готово: {report['generated']} сгенерировано, "
                f"{report['needs_review']} на ручную проверку, {report['failed']} с ошибками."
            )

# ---------------------------------------------------------------------------
# Actualization
# ---------------------------------------------------------------------------

with st.expander("🔄 Актуализировать документацию после изменений в коде", expanded=False):
    st.markdown(
        "Актуализация сравнивает текущий код с прошлым запуском. "
        "Заново генерируются только **новые** и **изменённые** эндпоинты, "
        "остальные копируются из прошлого запуска."
    )
    runs = load_runs(api_base_url)
    if not runs:
        st.info("Пока нет запусков. Сначала выполните генерацию.")
    else:
        run_options = {
            f"{item['run_id']} — {item.get('source_path', '')} — "
            f"{(item.get('git_commit') or '')[:8]}": item["run_id"]
            for item in runs
        }
        selected_label = st.selectbox("С чем сравнивать", list(run_options))
        if st.button("Актуализировать документацию", use_container_width=True):
            with st.spinner("Сравниваем структуру API и перегенерируем изменённое..."):
                response = api_request(
                    api_base_url,
                    "POST",
                    "/api/v1/actualize",
                    {
                        "source_path": source_path,
                        "previous_run_id": run_options[selected_label],
                        "top_k": top_k,
                        "max_retries": max_retries,
                    },
                )
            if response is not None:
                report = response.json()
                st.session_state.last_report = report
                st.success("Актуализация завершена. Результат — ниже.")

# ---------------------------------------------------------------------------
# History
# ---------------------------------------------------------------------------

with st.expander("🕓 История запусков", expanded=False):
    runs = load_runs(api_base_url)
    if not runs:
        st.info("Запусков пока нет.")
    else:
        st.dataframe(
            [
                {
                    "run_id": item.get("run_id"),
                    "Операция": item.get("operation"),
                    "Репозиторий": item.get("source_path"),
                    "Commit": (item.get("git_commit") or "")[:12],
                    "Начало": item.get("started_at"),
                    "Всего": item.get("endpoints_total"),
                    "Сгенерировано": item.get("generated"),
                    "На проверку": item.get("needs_review"),
                    "Ошибок": item.get("failed"),
                    "Без изменений": item.get("unchanged"),
                }
                for item in runs
            ],
            use_container_width=True,
            hide_index=True,
        )
        selected = st.selectbox("Показать отчёт", [item["run_id"] for item in runs])
        if st.button("Загрузить выбранный отчёт"):
            response = api_request(api_base_url, "GET", f"/api/v1/runs/{selected}", timeout=60)
            if response is not None:
                st.session_state.last_report = response.json()
                st.success("Отчёт загружен. Результат — ниже.")

# ---------------------------------------------------------------------------
# Result
# ---------------------------------------------------------------------------

if st.session_state.last_report:
    st.divider()
    render_report(st.session_state.last_report, api_base_url)
else:
    st.divider()
    st.caption("Здесь появится результат генерации или актуализации.")

# ---------------------------------------------------------------------------
# Status help
# ---------------------------------------------------------------------------

with st.expander("ℹ️ Что означают статусы и кнопки", expanded=False):
    st.markdown(
        """
- **Сгенерировано** — текст прошёл проверку, его можно использовать.
- **На ручную проверку** — после всех попыток остались ошибки; текст сохранён, но его нужно проверить человеку.
- **Ошибка** — LLM или пайплайн не смогли получить результат; смотрите сообщение в подробностях.
- **Без изменений** — при актуализации эндпоинт не менялся и был скопирован из прошлого запуска.

Кнопки:
- **Индексировать документацию** — загрузить примеры в RAG-базу. Обычно один раз перед первой генерацией.
- **Сгенерировать документацию** — полный проход по коду и создание новых файлов.
- **Актуализировать документацию** — сравнить с прошлым запуском и обновить только изменённое.
- **Загрузить выбранный отчёт** — открыть старый запуск без повторной генерации.
- **Скачать Markdown / OpenAPI / структуру API** — забрать готовые артефакты.
"""
    )
