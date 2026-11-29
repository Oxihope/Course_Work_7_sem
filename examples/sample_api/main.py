"""Sample FastAPI application used by DocForge demos and tests."""

from fastapi import APIRouter, FastAPI, Path, Query
from pydantic import BaseModel

app = FastAPI(title="Sample Shop API", version="1.0.0")
router = APIRouter(prefix="/items", tags=["items"])


class UserCreate(BaseModel):
    name: str
    email: str
    age: int | None = None


class UserResponse(BaseModel):
    id: int
    name: str
    email: str


class Item(BaseModel):
    id: int
    title: str
    price: float


@app.get("/health")
async def health() -> dict:
    """Проверка состояния сервиса."""
    return {"status": "ok"}


@app.post("/users", response_model=UserResponse, summary="Создать пользователя")
async def create_user(payload: UserCreate) -> UserResponse:
    """Создаёт нового пользователя и возвращает его данные."""
    return UserResponse(id=1, name=payload.name, email=payload.email)


@app.get("/users/{user_id}", response_model=UserResponse)
async def get_user(
    user_id: int = Path(..., description="Идентификатор пользователя"),
) -> UserResponse:
    """Возвращает пользователя по идентификатору."""
    return UserResponse(id=user_id, name="Иван", email="ivan@example.com")


@router.get("", response_model=list[Item])
async def list_items(
    limit: int = Query(10, ge=1, le=100, description="Количество элементов"),
) -> list[Item]:
    """Возвращает список товаров."""
    return [Item(id=1, title="Книга", price=10.0)][:limit]


@router.get("/{item_id}", response_model=Item)
async def get_item(
    item_id: int = Path(..., description="Идентификатор товара"),
) -> Item:
    """Возвращает товар по идентификатору."""
    return Item(id=item_id, title="Книга", price=10.0)
