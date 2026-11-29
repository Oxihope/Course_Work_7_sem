from __future__ import annotations

from pathlib import Path

from app.core.config import PROJECT_ROOT
from app.services.parser.ast_parser import AstParser

SAMPLE = PROJECT_ROOT / "examples" / "sample_api"


def test_parser_extracts_endpoints_and_models() -> None:
    spec = AstParser().parse_repo(SAMPLE)
    ids = {endpoint.id for endpoint in spec.endpoints}

    assert "POST /users" in ids
    assert "GET /users/{user_id}" in ids
    assert "GET /items" in ids
    assert "GET /items/{item_id}" in ids
    assert "GET /health" in ids

    user_create = spec.models["UserCreate"]
    assert {field.name for field in user_create.fields} == {"name", "email", "age"}
    assert next(field for field in user_create.fields if field.name == "name").required is True
    assert next(field for field in user_create.fields if field.name == "age").required is False


def test_parser_extracts_parameters_and_router_prefix() -> None:
    spec = AstParser().parse_repo(SAMPLE)
    endpoint = next(item for item in spec.endpoints if item.id == "GET /items")
    limit = next(parameter for parameter in endpoint.parameters if parameter.name == "limit")
    assert limit.location.value == "query"
    assert limit.required is False

    item_endpoint = next(item for item in spec.endpoints if item.id == "GET /items/{item_id}")
    item_id = next(parameter for parameter in item_endpoint.parameters if parameter.name == "item_id")
    assert item_id.location.value == "path"
    assert item_id.required is True

    items_endpoint = next(item for item in spec.endpoints if item.id == "GET /items")
    assert items_endpoint.response_is_list is True


def test_parser_extracts_body_and_response_models() -> None:
    spec = AstParser().parse_repo(SAMPLE)
    endpoint = next(item for item in spec.endpoints if item.id == "POST /users")
    assert endpoint.request_model == "UserCreate"
    assert endpoint.response_model == "UserResponse"
    assert endpoint.response_is_list is False
    assert endpoint.source_file.endswith("main.py")


def test_parser_collects_sqlmodel_classes(tmp_path) -> None:
    (tmp_path / "models.py").write_text(
        "from sqlmodel import SQLModel\n\n"
        "class User(SQLModel):\n"
        "    name: str\n"
        "    age: int | None = None\n",
        encoding="utf-8",
    )
    spec = AstParser().parse_repo(tmp_path)
    assert "User" in spec.models
    assert {field.name for field in spec.models["User"].fields} == {"name", "age"}
