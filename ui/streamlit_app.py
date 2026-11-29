"""Streamlit UI for DocForge.

Структура:
- Боковая панель: настройки API, Top-K, Max retries
- Вкладки: Генерация / Актуализация / История
- Каждая вкладка содержит свои результаты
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
    initial_sidebar_state="expanded",  # [Req 1]
)

# [Req 1] Добавили last_operation, чтобы каждая вкладка знала, её ли это результат
for key, default in (
    ("last_report", None),
    ("last_operation", None),  # "generate" | "actualize" | "history"
    ("last_markdown", None),
    ("last_openapi", None),
    ("ingest_message", None),
    ("source_path", "examples/sample_api"),
):
    if key not in st.session_state:
        st.session_state[key] = default


# ─────────────────────────────────────────────────────────────────────────────
# API helpers (без изменений)
# ─────────────────────────────────────────────────────────────────────────────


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
    """Без изменений (Req 7 — уже сделано)."""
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


# ─────────────────────────────────────────────────────────────────────────────
# render_report — переработан (Req 3, 4, 5, 6)
# ─────────────────────────────────────────────────────────────────────────────


STATUS_EMOJI = {
    "generated": "✅",
    "needs_review": "⚠️",
    "failed": "❌",
    "unchanged": "⏸",
}


def render_report(report: dict[str, Any], base_url: str) -> None:
    st.subheader(f"Результат запуска {report['run_id']}")

    # [Req 4] Метрики наверху с эмодзи
    cols = st.columns(5)
    cols[0].metric("📊 Всего эндпоинтов", report.get("endpoints_total", 0))
    cols[1].metric("✅ Сгенерировано", report.get("generated", 0))
    cols[2].metric("⚠️ На проверку", report.get("needs_review", 0))
    cols[3].metric("❌ Ошибок", report.get("failed", 0))
    cols[4].metric("⏸ Без изменений", report.get("unchanged", 0))

    if report.get("git_commit"):
        st.caption(f"Git: {report.get('git_branch') or '—'} / {report['git_commit'][:12]}")
    if report.get("duration_sec") is not None:
        st.caption(f"Время выполнения: {report['duration_sec']} с")

    warnings = report.get("warnings", [])
    if warnings:
        with st.expander(f"⚠️ Предупреждения парсера: {len(warnings)}"):
            for warning in warnings:
                st.write(f"- {warning}")

    # [Req 3] Карточки вместо таблицы; [Req 5] цветовые замечания
    results = report.get("endpoint_results", [])
    if results:
        st.markdown("#### 📋 Эндпоинты")
        for item in results:
            emoji = STATUS_EMOJI.get(item["status"], "❓")
            label = f"{emoji} `{item['endpoint_id']}` — {item['status']}"
            with st.expander(label):
                if item.get("error"):
                    st.error(item["error"])

                # Показываем сгенерированный текст сразу внутри карточки
                if item.get("text"):
                    st.markdown(item["text"])
                    st.divider()

                # [Req 5] Замечания — цветовая иерархия
                issues = item.get("issues", [])
                if issues:
                    st.markdown("**🔍 Замечания проверки**")
                    for issue in issues:
                        severity = issue.get("severity", "info")
                        msg = f"**{issue['rule_id']}**: {issue['message']}"
                        if severity == "error":
                            st.error(msg)
                        elif severity == "warning":
                            st.warning(msg)
                        else:
                            st.info(msg)
                else:
                    st.success("✅ Замечаний нет.")

                # Источники RAG — компактно
                sources = item.get("sources", [])
                if sources:
                    st.markdown("**📚 Источники RAG**")
                    for source in sources:
                        score = source.get("score")
                        score_str = f" (score={score})" if score is not None else ""
                        st.caption(f"• {source.get('source')}{score_str}")
                else:
                    st.caption("RAG не нашёл примеров.")

    # [Req 6] Diff — 4 колонки + expanders с деталями
    diff = report.get("diff")
    if diff:
        st.markdown("#### 🔄 Что изменилось с прошлого запуска")
        added = diff.get("added", [])
        changed = diff.get("changed", [])
        removed = diff.get("removed", [])
        unchanged = diff.get("unchanged", [])

        c1, c2, c3, c4 = st.columns(4)
        c1.success(f"➕ Добавлено: {len(added)}")
        c2.info(f"✏️ Изменено: {len(changed)}")
        c3.error(f"➖ Удалено: {len(removed)}")
        c4.caption(f"⏸ Без изменений: {len(unchanged)}")

        for title, entries, emoji in (
            ("Добавлены", added, "➕"),
            ("Изменены", changed, "✏️"),
            ("Удалены", removed, "➖"),
        ):
            if entries:
                with st.expander(f"{emoji} {title}: {len(entries)}"):
                    for entry in entries:
                        st.markdown(f"**`{entry['endpoint_id']}`**")
                        for detail in entry.get("details") or []:
                            st.markdown(f"  - {detail}")

    if report.get("artifacts"):
        st.markdown("#### 💾 Скачать результат")
        render_downloads(report, base_url, key_prefix="main")

        if st.session_state.last_markdown:
            with st.expander("👁 Предпросмотр Markdown"):
                st.markdown(st.session_state.last_markdown)
        if st.session_state.last_openapi:
            with st.expander("👁 Предпросмотр OpenAPI"):
                st.code(st.session_state.last_openapi, language="json")


# ─────────────────────────────────────────────────────────────────────────────
# [Req 1] Боковая панель с настройками
# ─────────────────────────────────────────────────────────────────────────────

with st.sidebar:
    st.header("⚙️ Панель управления")

    # 1. Сворачиваемая настройка подключения
    with st.expander("🔌 Подключение к API", expanded=False):
        api_base_url = st.text_input(
            "Адрес API",
            value=DEFAULT_API,
            help="Docker: http://api:8000. Локально: http://localhost:8000.",
        )

    # 2. Постоянно видимая информация о системе
    health = load_health(api_base_url)
    if health:
        st.success("✅ API доступен")
        st.caption(f"LLM: {health['llm_provider']} / {health['llm_model']}")
        st.caption(f"Эмбеддинги: {health['embedding_provider']}")
        st.caption(f"Хранилище: {health['vector_store']}")
        st.caption(f"RAG: {health['chunks']} фрагментов · правил: {health['rules']}")
    else:
        st.error("❌ API недоступен")
        st.caption("Запустите `uvicorn app.main:app --port 8000`.")

    st.divider()

    # 3. Постоянно видимые параметры
    st.subheader("🎛 Параметры")
    top_k = st.slider(
        "Top-K для RAG",
        min_value=1,
        max_value=10,
        value=3,
        help="Сколько фрагментов эталонной документации передавать в LLM.",
    )
    max_retries = st.slider(
        "Повторных попыток",
        min_value=0,
        max_value=5,
        value=2,
        help="Сколько раз перегенерировать текст при ошибках проверки.",
    )


# ─────────────────────────────────────────────────────────────────────────────
# Заголовок
# ─────────────────────────────────────────────────────────────────────────────

st.title("📄 DocForge")
st.markdown(
    "**Автоматическая генерация и актуализация документации для REST API на Python/FastAPI.** "
    "DocForge читает код, находит эндпоинты, подбирает похожие примеры через RAG, "
    "генерирует описания с помощью LLM и проверяет результат по правилам."
)


# ─────────────────────────────────────────────────────────────────────────────
# [Req 1] Вкладки
# ─────────────────────────────────────────────────────────────────────────────

tab_gen, tab_actual, tab_history = st.tabs(
    ["🚀 Генерация", "🔄 Актуализация", "🕓 История"]
)


# ===================== ВКЛАДКА: Генерация =====================
with tab_gen:
    st.caption("Порядок: 1) индексировать примеры → 2) выбрать проект → 3) сгенерировать.")

    # --- Шаг 1: индексация ---
    with st.container(border=True):
        st.subheader("Шаг 1. Примеры документации для RAG")
        st.markdown(
            "RAG ищет похожие примеры в эталонной документации. "
            "Без индексации LLM будет писать без примеров. "
            "Индексацию достаточно выполнить один раз (или после изменения документов)."
        )
        reference_docs_path = st.text_input(
            "Путь к эталонной документации",
            value="knowledge/reference_docs",
            key="ref_docs_path",
        )

        if st.button("📥 Индексировать документацию", use_container_width=True):
            # [Req 2] st.status вместо st.spinner
            with st.status("Индексация эталонной документации...", expanded=True) as status:
                st.write("📖 Читаем файлы, режем на фрагменты, считаем эмбеддинги...")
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
                        f"Проиндексировано фрагментов — {payload['chunks']}."
                    )
                    st.write(f"✅ Готово: {payload['chunks']} фрагментов.")
                    status.update(label="✅ Индексация завершена", state="complete")
                else:
                    status.update(label="❌ Ошибка индексации", state="error")

        if st.session_state.ingest_message:
            st.success(st.session_state.ingest_message)

    # --- Шаг 2: проект ---
    with st.container(border=True):
        st.subheader("Шаг 2. Проект")
        st.markdown(
            "Укажите папку с Python-кодом FastAPI. DocForge **не запускает** код, "
            "а только читает `.py`-файлы и ищет декораторы маршрутов."
        )
        available_dirs = load_directories(api_base_url)
        current_source = st.session_state.get("source_path", "examples/sample_api")
        if available_dirs and current_source not in available_dirs:
            available_dirs = [current_source] + available_dirs

        if available_dirs:
            selected = st.selectbox(
                "📁 Доступные папки",
                available_dirs,
                index=available_dirs.index(current_source)
                if current_source in available_dirs
                else 0,
            )
            if selected != current_source:
                st.session_state.source_path = selected
        else:
            manual = st.text_input("Путь к папке", value=current_source)
            if manual != current_source:
                st.session_state.source_path = manual

        source_path = st.session_state.get("source_path", "examples/sample_api")
        st.caption(f"Выбрано: `{source_path}`")

    # --- Шаг 3: генерация ---
    with st.container(border=True):
        st.subheader("Шаг 3. Генерация")

        if health and health.get("chunks", 0) == 0:
            st.warning(
                "RAG-база пуста. Сначала выполните шаг 1 — «Индексировать документацию»."
            )

        if st.button("🚀 Сгенерировать документацию", type="primary", use_container_width=True):
            # [Req 2] st.status
            with st.status("Генерация документации...", expanded=True) as status:
                st.write("📤 Отправка запроса к API...")
                st.caption("API выполняет: парсинг AST → RAG-поиск → LLM-генерация → верификация.")
                st.caption("Для больших API это может занять несколько минут.")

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
                    st.session_state.last_operation = "generate"
                    st.write(
                        f"✅ Готово. Сгенерировано: {report['generated']}, "
                        f"на проверку: {report['needs_review']}, "
                        f"ошибок: {report['failed']}."
                    )
                    status.update(label="✅ Генерация завершена", state="complete")
                else:
                    status.update(label="❌ Ошибка генерации", state="error")

    # Результат — только если последняя операция была здесь
    if st.session_state.last_report and st.session_state.last_operation == "generate":
        st.divider()
        render_report(st.session_state.last_report, api_base_url)


# ===================== ВКЛАДКА: Актуализация =====================
with tab_actual:
    with st.container(border=True):
        st.subheader("Актуализация документации")
        st.markdown(
            "Сравнивает текущий код с прошлым запуском. Заново генерируются только "
            "**новые** и **изменённые** эндпоинты, остальные копируются из прошлого запуска."
        )
        runs = load_runs(api_base_url)
        if not runs:
            st.info("Запусков пока нет. Сначала выполните генерацию во вкладке «🚀 Генерация».")
        else:
            run_options = {
                f"{item['run_id']} — {(item.get('source_path') or '')} — "
                f"{(item.get('git_commit') or '')[:8]}": item["run_id"]
                for item in runs
            }
            selected_label = st.selectbox("С чем сравнивать", list(run_options))

            if st.button(
                "🔄 Актуализировать документацию",
                type="primary",
                use_container_width=True,
            ):
                source_path = st.session_state.get("source_path", "examples/sample_api")
                # [Req 2] st.status
                with st.status("Актуализация...", expanded=True) as status:
                    st.write("🔍 Сравниваем структуру API с прошлым запуском...")
                    st.write("🎯 Перегенерируем только изменённые и новые эндпоинты...")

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
                        st.session_state.last_operation = "actualize"
                        st.write(
                            f"✅ Готово. Новых: {report['generated']}, "
                            f"без изменений: {report['unchanged']}, "
                            f"на проверку: {report['needs_review']}."
                        )
                        status.update(label="✅ Актуализация завершена", state="complete")
                    else:
                        status.update(label="❌ Ошибка актуализации", state="error")

    if st.session_state.last_report and st.session_state.last_operation == "actualize":
        st.divider()
        render_report(st.session_state.last_report, api_base_url)


# ===================== ВКЛАДКА: История =====================
with tab_history:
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
                    "✅": item.get("generated"),
                    "⚠️": item.get("needs_review"),
                    "❌": item.get("failed"),
                    "⏸": item.get("unchanged"),
                }
                for item in runs
            ],
            use_container_width=True,
            hide_index=True,
        )
        selected = st.selectbox("Показать отчёт", [item["run_id"] for item in runs])
        if st.button("📂 Загрузить выбранный отчёт"):
            response = api_request(
                api_base_url, "GET", f"/api/v1/runs/{selected}", timeout=60
            )
            if response is not None:
                st.session_state.last_report = response.json()
                st.session_state.last_operation = "history"

    if st.session_state.last_report and st.session_state.last_operation == "history":
        st.divider()
        render_report(st.session_state.last_report, api_base_url)


# ─────────────────────────────────────────────────────────────────────────────
# Справка по статусам (внизу)
# ─────────────────────────────────────────────────────────────────────────────

st.divider()
with st.expander("ℹ️ Справка по статусам", expanded=False):
    st.markdown(
        """
- **✅ Сгенерировано** — текст прошёл проверку по правилам.
- **⚠️ На ручную проверку** — после всех попыток остались ошибки; текст сохранён, но его нужно проверить человеку.
- **❌ Ошибка** — LLM или пайплайн не смогли получить результат.
- **⏸ Без изменений** — при актуализации эндпоинт не менялся и был скопирован из прошлого запуска.
"""
    )    