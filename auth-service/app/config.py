"""Налаштування сервісу. Усі значення приходять зі змінних оточення."""

import os
from datetime import timedelta

DATABASE_URL = os.environ["DATABASE_URL"]
RABBITMQ_URL = os.environ.get("RABBITMQ_URL", "amqp://rabbitmq:5672/")
JWT_KEY_FILE = os.environ.get("JWT_KEY_FILE", "/keys/jwt-private.pem")

JWT_ISSUER = "fitness-auth"
JWT_AUDIENCE = "fitness-plan"

ACCESS_TTL = timedelta(minutes=10)
SESSION_TTL = timedelta(days=30)

# Скільки часу після ротації ще приймаємо попередній refresh-токен. Потрібно,
# коли сторінку перезавантажили, не дочекавшись відповіді з новою cookie.
REFRESH_GRACE = timedelta(seconds=10)

# Secure-cookie передається лише по HTTPS. False допустимо тільки локально.
COOKIE_SECURE = os.environ.get("COOKIE_SECURE", "true").lower() == "true"
