# Фітнес-план

Мікросервісний застосунок: сервіс аутентифікації та авторизації (7.a) і сервіс управління цілями (7.b).

## Запуск

Потрібен Docker з Compose.

```
cp .env.example .env
docker compose up --build
```

- Сторінка: http://localhost:8080
- Документація API (Swagger): http://localhost:8080/api/auth/docs і http://localhost:8080/api/goals/docs
- Grafana: http://localhost:3000 (користувач `admin`, пароль `GRAFANA_ADMIN_PASSWORD` з `.env`)
- RabbitMQ: http://localhost:15672 (користувач `fitness`, пароль `RABBITMQ_PASSWORD` з `.env`)

Якщо `.env` уже є з попередньої версії, додайте до нього `GOALS_DB_PASSWORD` і `RABBITMQ_PASSWORD`, зразок у `.env.example`.

Паролі баз, RabbitMQ та Grafana застосовуються лише під час першого запуску. Щоб змінити їх потім, видаліть дані: `docker compose down -v`.

## Склад

```
браузер ── frontend (nginx) ─┬─ auth-service (FastAPI) ─── auth-db (PostgreSQL)
                             │        │ user.deleted
                             │     RabbitMQ
                             │        ▼
                             └─ goals-service (FastAPI) ── goals-db (PostgreSQL)

auth-service, goals-service, RabbitMQ ── /metrics ──► prometheus ── grafana
```

| Частина | Відповідає за |
| --- | --- |
| `frontend` | Сторінка та єдина точка входу: `/api/...` передає сервісам, обмежує підбір пароля |
| `auth-service` | Користувачі, паролі, сесії, профілі |
| `goals-service` | Фітнес-цілі користувача |
| `auth-db`, `goals-db` | Власні бази сервісів в окремих мережах, недоступні іншим сервісам |
| `rabbitmq` | Передає події між сервісами |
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
| `GET /api/goals` | Мої цілі, фільтри `?horizon=short\|long` і `?status=active\|achieved` |
| `POST /api/goals` | Нова ціль |
| `GET`, `PUT`, `DELETE /api/goals/{id}` | Переглянути, змінити, видалити ціль |
| `PUT /api/goals/{id}/status` | Позначити досягнутою або повернути в роботу |

## Цілі

- Мета: схуднення, набір м'язової маси або підтримка здоров'я. Для перших двох потрібні початкова й цільова вага, сервіс рахує зміну ваги на тиждень.
- Ціль до 90 днів короткострокова, довша довгострокова. Це визначає сам сервіс за датою, межа задана в `goals-service/app/config.py`.
- Користувач бачить лише власні цілі. На запит чужої сервіс відповідає 404.

## Події

Коли користувач видаляє акаунт, його цілі теж мають зникнути, але `auth-service` не має доступу до бази цілей. Тому він надсилає подію:

1. `auth-service` в одній транзакції видаляє користувача й записує подію в таблицю `outbox`.
2. Окремий потік передає подію в RabbitMQ (exchange `fitness.events`, ключ `user.deleted`) і після підтвердження видаляє її з `outbox`.
3. `goals-service` читає чергу `goals.user-deleted`, видаляє цілі та підтверджує обробку.

Якщо RabbitMQ або `goals-service` не працює, подія чекає і нічого не губиться. Повторна доставка безпечна.

## Як це захищено

- Паролі зберігаються як хеші Argon2id.
- Access-токен (JWT, ES256) живе 10 хвилин і лише в пам'яті сторінки.
- Refresh-токен лежить в httpOnly-cookie, у базі є тільки його хеш. Після кожного використання він змінюється; повторне використання старого закриває сесію.
- Вихід видаляє сесію. `auth-service` відхиляє токен одразу, інші сервіси прийматимуть його до кінця 10 хвилин, бо перевіряють лише підпис.

## Як підключити ще один сервіс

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

Далі: додати сервіс у `docker-compose.yml` (мережа `edge`), `upstream` і `location` у `frontend/nginx.conf`, пункт меню й секцію в `index.html`. З `app.js` сервіс викликається через `request()` з `api.js`.

Щоб сервіс з'явився в Grafana:

1. Він має віддавати `/metrics` з назвами `http_requests_total` і `http_request_duration_seconds`. Для FastAPI досить скопіювати `app/metrics.py` без рядків про `auth_events`.
2. Додайте його до мережі `monitoring` у `docker-compose.yml`.
3. Додайте `job` у `monitoring/prometheus.yml` і виконайте `docker compose restart prometheus`.

## Тести

Тести очищують базу, тому їм потрібна окрема. Приклад для `auth-service`, для `goals-service` усе так само:

```
docker run -d --name test-db -p 5433:5432 -e POSTGRES_PASSWORD=test postgres:17-alpine
cd auth-service
pip install -r requirements-dev.txt
TEST_DATABASE_URL=postgresql+psycopg://postgres:test@localhost:5433/postgres python -m pytest
```

У PowerShell змінну задайте окремо: `$env:TEST_DATABASE_URL="..."`.

## Чого тут немає

- Відстеження прогресу й автоматичного коригування цілей (7.b.iii, необов'язково).
- Ролей (7.a.iii, необов'язково), підтвердження пошти та відновлення пароля.
- Міграцій: таблиці створюються під час старту. Зміна наявних таблиць потребуватиме Alembic.
