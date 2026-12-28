"""Налаштування сервісу. Адреси й паролі приходять зі змінних оточення."""

import os
from datetime import timedelta

DATABASE_URL = os.environ["DATABASE_URL"]
RABBITMQ_URL = os.environ.get("RABBITMQ_URL", "amqp://rabbitmq:5672/")

# Публічний ключ auth-service. Спільного секрету між сервісами немає.
JWKS_URL = os.environ.get("JWKS_URL", "http://auth-service:8000/api/auth/jwks.json")
JWT_ISSUER = "fitness-auth"
JWT_AUDIENCE = "fitness-plan"

# Ціль до 90 днів короткострокова, довша вже довгострокова.
SHORT_TERM_MAX = timedelta(days=90)
# Захист від помилок у році, наприклад 2206 замість 2026.
DEADLINE_MAX = timedelta(days=5 * 365)
