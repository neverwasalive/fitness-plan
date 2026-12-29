# Фітнес-план

Командний проєкт з мікросервісної архітектури, варіант 7. ХНУРЕ, ІТШІ-23-1.

- Проценко Д. (тімлід): `auth-service`, вхід і профіль
- Андрєєв А.: `goals-service`, цілі

## Запуск

```
cp .env.example .env
docker compose up --build
```

| Що | Адреса | Вхід |
| --- | --- | --- |
| Сайт | http://localhost:8080 | реєстрація на сайті |
| API входу | http://localhost:8080/api/auth/docs | |
| API цілей | http://localhost:8080/api/goals/docs | |
| Grafana | http://localhost:3000 | `admin`, пароль з `.env` |
| RabbitMQ | http://localhost:15672 | `fitness`, пароль з `.env` |

## Kubernetes

Скрипт запускає k3s у контейнері Docker і розгортає в ньому весь застосунок. Потрібен той самий `.env`.

```
./k8s/deploy.sh
```

Сайт: http://localhost:8081, Grafana: http://localhost:3001. Прибрати кластер: `docker rm -fv fitness-k3s`.

## Стек

Python (FastAPI), PostgreSQL, RabbitMQ, nginx, Prometheus, Grafana.

У кожного сервісу своя база. Після видалення акаунта `auth-service` надсилає подію в RabbitMQ, і `goals-service` видаляє цілі користувача.

## Тести

Потрібна окрема порожня база, тести її очищують.

```
docker run -d -p 5433:5432 -e POSTGRES_PASSWORD=test postgres:17-alpine
cd goals-service
pip install -r requirements-dev.txt
TEST_DATABASE_URL=postgresql+psycopg://postgres:test@localhost:5433/postgres python -m pytest
```

Для `auth-service` так само.
