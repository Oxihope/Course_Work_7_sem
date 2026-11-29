from __future__ import annotations

from pathlib import Path

from app.services.parser.ast_parser import AstParser


def test_parser_skips_dependency_aliases(tmp_path: Path) -> None:
    (tmp_path / "deps.py").write_text(
        """
from typing import Annotated
from fastapi import Depends

SessionDep = Annotated[object, Depends(lambda: None)]
""",
        encoding="utf-8",
    )
    (tmp_path / "routes.py").write_text(
        """
from fastapi import APIRouter
from deps import SessionDep

router = APIRouter()


@router.get("/items")
def list_items(session: SessionDep, limit: int = 10) -> dict:
    \"\"\"List items.\"\"\"
    return {"limit": limit}
""",
        encoding="utf-8",
    )

    spec = AstParser().parse_repo(tmp_path)
    endpoint = next(item for item in spec.endpoints if item.id == "GET /items")
    names = {parameter.name for parameter in endpoint.parameters}
    assert "session" not in names
    assert "limit" in names


def test_parser_skips_depends_default(tmp_path: Path) -> None:
    (tmp_path / "main.py").write_text(
        """
from fastapi import Depends, FastAPI

app = FastAPI()


def get_db():
    return object()


@app.get("/health")
def health(db=Depends(get_db)) -> dict:
    \"\"\"Health.\"\"\"
    return {"status": "ok"}
""",
        encoding="utf-8",
    )

    spec = AstParser().parse_repo(tmp_path)
    endpoint = next(item for item in spec.endpoints if item.id == "GET /health")
    assert endpoint.parameters == []
