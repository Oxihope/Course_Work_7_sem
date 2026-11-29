from __future__ import annotations

import json

from app.models.domain import ApiSpec, EndpointSpec, ModelSpec
from app.models.reports import DiffEntry, DiffReport


def diff_specs(old_spec: ApiSpec, new_spec: ApiSpec) -> DiffReport:
    old_endpoints = {endpoint.id: endpoint for endpoint in old_spec.endpoints}
    new_endpoints = {endpoint.id: endpoint for endpoint in new_spec.endpoints}

    added: list[DiffEntry] = []
    changed: list[DiffEntry] = []
    removed: list[DiffEntry] = []
    unchanged: list[DiffEntry] = []

    for endpoint_id, new_endpoint in new_endpoints.items():
        if endpoint_id not in old_endpoints:
            added.append(DiffEntry(endpoint_id=endpoint_id, change_type="added"))
            continue

        old_endpoint = old_endpoints[endpoint_id]
        old_fingerprint = endpoint_fingerprint(old_endpoint, old_spec)
        new_fingerprint = endpoint_fingerprint(new_endpoint, new_spec)
        if old_fingerprint == new_fingerprint:
            unchanged.append(DiffEntry(endpoint_id=endpoint_id, change_type="unchanged"))
        else:
            changed.append(
                DiffEntry(
                    endpoint_id=endpoint_id,
                    change_type="changed",
                    details=_change_details(old_endpoint, new_endpoint, old_spec, new_spec),
                )
            )

    for endpoint_id in old_endpoints:
        if endpoint_id not in new_endpoints:
            removed.append(DiffEntry(endpoint_id=endpoint_id, change_type="removed"))

    return DiffReport(
        added=added,
        changed=changed,
        removed=removed,
        unchanged=unchanged,
    )


def endpoint_fingerprint(endpoint: EndpointSpec, api_spec: ApiSpec) -> str:
    payload = {
        "method": endpoint.method,
        "path": endpoint.path,
        "parameters": sorted(
            (
                {
                    "name": parameter.name,
                    "annotation": parameter.annotation,
                    "location": parameter.location.value,
                    "required": parameter.required,
                }
                for parameter in endpoint.parameters
            ),
            key=lambda item: item["name"],
        ),
        "request_model": _model_fingerprint(endpoint.request_model, api_spec),
        "response_model": _model_fingerprint(endpoint.response_model, api_spec),
        "response_is_list": endpoint.response_is_list,
    }
    return json.dumps(payload, ensure_ascii=False, sort_keys=True)


def _model_fingerprint(model_name: str | None, api_spec: ApiSpec) -> dict | None:
    if not model_name:
        return None
    model = api_spec.models.get(model_name)
    if model is None:
        return {"name": model_name, "fields": None}
    return _model_payload(model)


def _model_payload(model: ModelSpec) -> dict:
    return {
        "name": model.name,
        "fields": sorted(
            (
                {
                    "name": field.name,
                    "annotation": field.annotation,
                    "required": field.required,
                }
                for field in model.fields
            ),
            key=lambda item: item["name"],
        ),
    }


def _change_details(
    old_endpoint: EndpointSpec,
    new_endpoint: EndpointSpec,
    old_spec: ApiSpec,
    new_spec: ApiSpec,
) -> list[str]:
    details: list[str] = []
    old_params = {parameter.name: parameter for parameter in old_endpoint.parameters}
    new_params = {parameter.name: parameter for parameter in new_endpoint.parameters}

    for name in sorted(set(new_params) - set(old_params)):
        details.append(f"Добавлен параметр: {name}")
    for name in sorted(set(old_params) - set(new_params)):
        details.append(f"Удалён параметр: {name}")
    for name in sorted(set(old_params) & set(new_params)):
        if old_params[name].annotation != new_params[name].annotation:
            details.append(
                f"Изменён тип параметра {name}: {old_params[name].annotation} -> {new_params[name].annotation}"
            )

    if old_endpoint.request_model != new_endpoint.request_model:
        details.append(
            f"Изменена модель запроса: {old_endpoint.request_model} -> {new_endpoint.request_model}"
        )
    if old_endpoint.response_model != new_endpoint.response_model:
        details.append(
            f"Изменена модель ответа: {old_endpoint.response_model} -> {new_endpoint.response_model}"
        )

    old_request = old_spec.models.get(old_endpoint.request_model or "")
    new_request = new_spec.models.get(new_endpoint.request_model or "")
    if (old_request is None) != (new_request is None):
        details.append("Изменился состав модели запроса")
    elif old_request and new_request and _model_payload(old_request) != _model_payload(new_request):
        details.append("Изменились поля модели запроса")

    old_response = old_spec.models.get(old_endpoint.response_model or "")
    new_response = new_spec.models.get(new_endpoint.response_model or "")
    if (old_response is None) != (new_response is None):
        details.append("Изменился состав модели ответа")
    elif old_response and new_response and _model_payload(old_response) != _model_payload(new_response):
        details.append("Изменились поля модели ответа")

    return details or ["Изменилась структура эндпоинта"]
