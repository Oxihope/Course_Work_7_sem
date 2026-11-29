"""Deterministic offline LLM used by tests and emergency demos.

It is not a language model: it renders a valid documentation section from the
parsed endpoint structure. This keeps the pipeline testable without network.
"""

from __future__ import annotations

from app.models.domain import ApiSpec, EndpointSpec, FieldSpec, ModelSpec, ParameterLocation
from app.services.llm.base import LLMRequest


class StubLLM:
    async def generate(self, request: LLMRequest) -> str:
        return self.render(request.endpoint, request.api_spec, request.attempt)

    def render(self, endpoint: EndpointSpec, api_spec: ApiSpec, attempt: int = 0) -> str:
        lines: list[str] = [f"### {endpoint.method} {endpoint.path}", ""]
        description = endpoint.description or endpoint.summary or (
            f"Эндпоинт {endpoint.method} {endpoint.path} выполняет операцию API."
        )
        lines.append(f"**Описание.** {description.strip()}")
        if attempt:
            lines.append("")
            lines.append("Описание уточнено с учётом замечаний автоматической проверки.")
        lines.append("")

        lines.append("**Параметры:**")
        lines.append("")
        if endpoint.parameters:
            lines.append("| Имя | Расположение | Тип | Обязательный | Описание |")
            lines.append("| --- | --- | --- | --- | --- |")
            for parameter in endpoint.parameters:
                lines.append(
                    "| `{name}` | {location} | `{annotation}` | {required} | {description} |".format(
                        name=parameter.name,
                        location=parameter.location.value,
                        annotation=parameter.annotation,
                        required="да" if parameter.required else "нет",
                        description=parameter.description or "—",
                    )
                )
        else:
            lines.append("Параметры отсутствуют.")
        lines.append("")

        request_model = api_spec.models.get(endpoint.request_model) if endpoint.request_model else None
        if request_model:
            lines.extend(self._model_table("Модель запроса", request_model))
            lines.append("")

        response_model = api_spec.models.get(endpoint.response_model) if endpoint.response_model else None
        if response_model:
            lines.extend(self._model_table("Модель ответа", response_model))
            lines.append("")

        lines.append("**Пример запроса:**")
        lines.append("")
        lines.append("```http")
        lines.extend(self._example_request(endpoint, request_model))
        lines.append("```")
        lines.append("")

        lines.append("**Пример ответа:**")
        lines.append("")
        lines.append("```json")
        lines.append(self._example_response(response_model, endpoint.response_is_list))
        lines.append("```")
        lines.append("")

        return "\n".join(lines)

    @staticmethod
    def _model_table(title: str, model: ModelSpec) -> list[str]:
        lines = [f"**{title} `{model.name}`:**", ""]
        if not model.fields:
            lines.append("Поля отсутствуют.")
            return lines
        lines.append("| Поле | Тип | Обязательное |")
        lines.append("| --- | --- | --- |")
        for field in model.fields:
            lines.append(
                f"| `{field.name}` | `{field.annotation}` | {'да' if field.required else 'нет'} |"
            )
        return lines

    @staticmethod
    def _example_request(endpoint: EndpointSpec, request_model: ModelSpec | None) -> list[str]:
        path = endpoint.path
        query_parts: list[str] = []
        for parameter in endpoint.parameters:
            if parameter.location == ParameterLocation.PATH:
                path = path.replace(f"{{{parameter.name}}}", _sample_scalar(parameter.annotation))
            elif parameter.location == ParameterLocation.QUERY:
                query_parts.append(f"{parameter.name}={_sample_scalar(parameter.annotation)}")

        target = path
        if query_parts:
            target += "?" + "&".join(query_parts)

        lines = [f"{endpoint.method} {target}"]
        if request_model is not None:
            lines.append("Content-Type: application/json")
            lines.append("")
            lines.append(_json_example(request_model))
        return lines

    @staticmethod
    def _example_response(response_model: ModelSpec | None, is_list: bool = False) -> str:
        if response_model is None:
            payload = '{\n  "status": "ok"\n}'
        else:
            payload = _json_example(response_model)
        if is_list:
            return f"[\n{_indent(payload, 2)}\n]"
        return payload


def _sample_scalar(annotation: str) -> str:
    lowered = annotation.lower()
    if "int" in lowered:
        return "1"
    if "float" in lowered or "decimal" in lowered:
        return "1.0"
    if "bool" in lowered:
        return "true"
    return "value"


def _sample_value(field: FieldSpec) -> object:
    annotation = field.annotation.lower()
    if "int" in annotation:
        return 1
    if "float" in annotation or "decimal" in annotation:
        return 1.0
    if "bool" in annotation:
        return True
    if "list" in annotation:
        return []
    if "dict" in annotation:
        return {}
    return "value"


def _json_example(model: ModelSpec) -> str:
    import json

    payload = {field.name: _sample_value(field) for field in model.fields}
    return json.dumps(payload, ensure_ascii=False, indent=2)


def _indent(text: str, spaces: int) -> str:
    prefix = " " * spaces
    return "\n".join(prefix + line for line in text.splitlines())
