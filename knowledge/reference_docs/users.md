# Пользователи

## Создание пользователя

Эндпоинт `POST /users` создаёт нового пользователя. В теле запроса передаётся модель `UserCreate` с полями `name`, `email` и необязательным `age`. Ответ содержит модель `UserResponse` с полями `id`, `name` и `email`.

Пример запроса:

```http
POST /users
Content-Type: application/json

{
  "name": "Иван",
  "email": "ivan@example.com",
  "age": 25
}
```

Пример ответа:

```json
{
  "id": 1,
  "name": "Иван",
  "email": "ivan@example.com"
}
```

## Получение пользователя

Эндпоинт `GET /users/{user_id}` возвращает пользователя по идентификатору. Параметр `user_id` передаётся в пути и является обязательным. Ответ содержит модель `UserResponse`.

Пример запроса:

```http
GET /users/1
```

Пример ответа:

```json
{
  "id": 1,
  "name": "Иван",
  "email": "ivan@example.com"
}
```
