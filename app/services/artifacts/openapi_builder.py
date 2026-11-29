from __future__ import annotations

from app.models.domain import ApiSpec, EndpointSpec, ModelSpec


def _schema_for_annotation(annotation: str, api_spec: ApiSpec) -> dict:
    value = annotation.strip().strip("'\"")
    nullable = False

    if value.startswith("Optional[") and value.endswith("]"):
        value = value[len("Optional[") : -1]
        nullable = True
    if value.endswith("| None"):
        value = value[: -len("| None")].strip()
        nullable = True

    if value.startswith("list[") and value.endswith("]"):
        item = value[len("list[") : -1]
        schema = {"type": "array", "items": _schema_for_annotation(item, api_spec)}
    elif value.startswith("List[") and value.endswith("]"):
        item = value[len("List[") : -1]
        schema = {"type": "array", "items": _schema_for_annotation(item, api_spec)}
    elif value in {"int", "Integer"}:
        schema = {"type": "integer"}
    elif value in {"float", "Decimal"}:
        schema = {"type": "number"}
    elif value in {"bool", "Boolean"}:
        schema = {"type": "boolean"}
    elif value in {"str", "string"}:
        schema = {"type": "string"}
    elif value in {"dict", "Dict", "Any", "object"}:
        schema = {"type": "object"}
    elif value in api_spec.models:
        schema = {"$ref": f"#/components/schemas/{value}"}
    else:
        schema = {"type": "string"}

    if nullable:
        schema["nullable"] = True
    return schema


def _model_schema(model: ModelSpec, api_spec: ApiSpec) -> dict:
    properties = {
        field.name: _schema_for_annotation(field.annotation, api_spec) for field in model.fields
    }
    required = [field.name for field in model.fields if field.required]
    schema: dict = {"type": "object", "properties": properties}
    if required:
        schema["required"] = required
    return schema


def _referenced_model(annotation: str, api_spec: ApiSpec) -> str | None:
    value = annotation.strip().strip("'\"")
    if value.startswith("Optional[") and value.endswith("]"):
        value = value[len("Optional[") : -1]
    if value.startswith("list[") and value.endswith("]"):
        value = value[len("list[") : -1]
    elif value.startswith("List[") and value.endswith("]"):
        value = value[len("List[") : -1]
    value = value.strip()
    return value if value in api_spec.models else None


def build_openapi(spec: ApiSpec, title: str = "Generated API") -> dict:
    paths: dict[str, dict] = {}
    used_models: set[str] = set()

    for endpoint in spec.endpoints:
        operation = {
            "summary": endpoint.summary or endpoint.function_name,
            "description": endpoint.description or "",
            "tags": endpoint.tags,
            "parameters": [],
            "responses": {},
        }

        for parameter in endpoint.parameters:
            operation["parameters"].append(
                {
                    "name": parameter.name,
                    "in": parameter.location.value
                    if parameter.location.value in {"path", "query", "header"}
                    else "query",
                    "required": parameter.required,
                    "description": parameter.description or "",
                    "schema": _schema_for_annotation(parameter.annotation, spec),
                }
            )

        if endpoint.request_model:
            used_models.add(endpoint.request_model)
            operation["requestBody"] = {
                "required": True,
                "content": {
                    "application/json": {
                        "schema": {"$ref": f"#/components/schemas/{endpoint.request_model}"}
                    }
                },
            }

        if endpoint.response_model:
            used_models.add(endpoint.response_model)
            response_schema = {"$ref": f"#/components/schemas/{endpoint.response_model}"}
        else:
            response_schema = {"type": "object"}
        if endpoint.response_is_list:
            response_schema = {"type": "array", "items": response_schema}
        operation["responses"]["200"] = {
            "description": "Успешный ответ",
            "content": {"application/json": {"schema": response_schema}},
        }

        paths.setdefault(endpoint.path, {})[endpoint.method.lower()] = operation

    schemas: dict[str, dict] = {}
    pending = list(used_models)
    while pending:
        model_name = pending.pop()
        model = spec.models.get(model_name)
        if model is None or model_name in schemas:
            continue
        schemas[model_name] = _model_schema(model, spec)
        for field in model.fields:
            referenced = _referenced_model(field.annotation, spec)
            if referenced and referenced not in schemas:
                pending.append(referenced)

    return {
        "openapi": "3.0.3",
        "info": {"title": title, "version": "1.0.0"},
        "paths": paths,
        "components": {"schemas": schemas},
    }
