from __future__ import annotations

from pathlib import Path

from app.services.parser.ast_parser import AstParser


def test_parser_resolves_include_router_prefix(tmp_path: Path) -> None:
    (tmp_path / "users.py").write_text(
        """
from fastapi import APIRouter

router = APIRouter()


@router.get("/{user_id}")
async def get_user(user_id: int) -> dict:
    \"\"\"Get a user.\"\"\"
    return {"id": user_id}
""",
        encoding="utf-8",
    )
    (tmp_path / "main.py").write_text(
        """
from fastapi import FastAPI
import users

app = FastAPI()
app.include_router(users.router, prefix="/users")
""",
        encoding="utf-8",
    )

    spec = AstParser().parse_repo(tmp_path)
    ids = {endpoint.id for endpoint in spec.endpoints}
    assert "GET /users/{user_id}" in ids
