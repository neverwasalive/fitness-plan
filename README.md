# Фітнес-план: сервіс аутентифікації та авторизації (7.a)

## Запуск

Потрібен Docker з Compose.

```
cp .env.example .env
docker compose up --build
```

- Сторінка: http://localhost:8080
- Документація API (Swagger): http://localhost:8080/api/auth/docs
- Grafana: http://localhost:3000 (користувач `admin`, пароль `GRAFANA_ADMIN_PASSWORD` з `.env`)

Паролі бази та Grafana застосовуються лише під час першого запуску. Щоб змінити їх потім, видаліть дані: `docker compose down -v`.

## Склад

```
браузер ── frontend (nginx) ── auth-service (FastAPI) ── auth-db (PostgreSQL)
                                   │ /metrics
                               prometheus ── grafana
```

| Частина | Відповідає за |
| --- | --- |
| `frontend` | Сторінка та єдина точка входу: `/api/...` передає сервісам, обмежує підбір пароля |
| `auth-service` | Користувачі, паролі, сесії, профілі |
| `auth-db` | Власна база сервісу в окремій мережі, недоступна іншим сервісам |
| `prometheus` | Кожні 5 секунд збирає метрики сервісів і зберігає їх |
| `grafana` | Панель «Сервіси фітнес-плану»: стан, навантаження, час відповіді, помилки, входи |

## API

| Метод і шлях | Дія |
| --- | --- |
| `POST /api/auth/register` | Реєстрація, одразу з входом |
| `POST /api/auth/login` | Вхід |
| `POST /api/auth/refresh` | Новий access-токен за cookie |
| `POST /api/auth/logout` | Вихід |
| `GET /api/auth/jwks.json` | Публічний ключ для інших сервісів |
| `GET /api/users/me` | Профіль |
| `PATCH /api/users/me` | Зміна профілю |
| `PUT /api/users/me/password` | Зміна пароля |
| `DELETE /api/users/me` | Видалення акаунта |

## Як це захищено

- Паролі зберігаються як хеші Argon2id.
- Access-токен (JWT, ES256) живе 10 хвилин і лише в пам'яті сторінки.
- Refresh-токен лежить в httpOnly-cookie, у базі є тільки його хеш. Після кожного використання він змінюється; повторне використання старого закриває сесію.
- Вихід видаляє сесію. `auth-service` відхиляє токен одразу, інші сервіси прийматимуть його до кінця 10 хвилин, бо перевіряють лише підпис.

## Як підключити інший сервіс

Спільний секрет і доступ до бази не потрібні, досить публічного ключа. Приклад для Python (`pip install "pyjwt[crypto]"`):

```python
import jwt

keys = jwt.PyJWKClient("http://auth-service:8000/api/auth/jwks.json")

def user_id(token: str) -> str:
    key = keys.get_signing_key_from_jwt(token)
    claims = jwt.decode(token, key, algorithms=["ES256"],
                        audience="fitness-plan", issuer="fitness-auth")
    return claims["sub"]
```

Далі: додати сервіс у `docker-compose.yml` (мережа `edge`), `location` у `frontend/nginx.conf`, пункт меню й секцію в `index.html`. З `app.js` сервіс викликається через `request()` з `api.js`.

Щоб сервіс з'явився в Grafana:

1. Він має віддавати `/metrics` з назвами `http_requests_total` і `http_request_duration_seconds`. Для FastAPI досить скопіювати `app/metrics.py` без рядків про `auth_events`.
2. Додайте його до мережі `monitoring` у `docker-compose.yml`.
3. Додайте `job` у `monitoring/prometheus.yml` і виконайте `docker compose restart prometheus`.

## Тести

Тести очищують базу, тому їм потрібна окрема:

```
docker run -d --name auth-test-db -p 5433:5432 -e POSTGRES_PASSWORD=test postgres:17-alpine
cd auth-service
pip install -r requirements-dev.txt
TEST_DATABASE_URL=postgresql+psycopg://postgres:test@localhost:5433/postgres python -m pytest
```

У PowerShell змінну задайте окремо: `$env:TEST_DATABASE_URL="..."`.

## Чого тут немає

- RabbitMQ: обов'язковий для всього проєкту, додається разом із другим сервісом.
- Ролей (7.a.iii, необов'язково), підтвердження пошти та відновлення пароля.
- Міграцій: таблиці створюються під час старту. Зміна наявних таблиць потребуватиме Alembic.
