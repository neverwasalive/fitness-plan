"""Події з RabbitMQ: коли користувач видалив акаунт, видаляємо його цілі."""

import json
import logging
import threading
import uuid

import pika
from pika.exceptions import AMQPError
from sqlalchemy import delete
from sqlalchemy.exc import SQLAlchemyError

from . import config
from .db import make_db
from .models import Goal

EXCHANGE = "fitness.events"
QUEUE = "goals.user-deleted"
ROUTING_KEY = "user.deleted"
RETRY_SECONDS = 5

log = logging.getLogger("uvicorn.error")


def delete_goals(user_id: uuid.UUID) -> None:
    # Повторна доставка тієї самої події безпечна: видаляти буде вже нічого.
    with make_db.begin() as db:
        db.execute(delete(Goal).where(Goal.user_id == user_id))


def on_user_deleted(channel, method, _properties, body: bytes) -> None:
    try:
        user_id = uuid.UUID(json.loads(body)["user_id"])
    except (ValueError, KeyError, TypeError, AttributeError):
        log.error("Незрозуміла подія %s, пропускаємо", ROUTING_KEY)
        channel.basic_reject(method.delivery_tag, requeue=False)
        return
    delete_goals(user_id)
    # Підтверджуємо лише після запису в базу. Якщо сервіс впаде раніше,
    # RabbitMQ доставить подію ще раз.
    channel.basic_ack(method.delivery_tag)
    log.info("Подію %s оброблено, цілі користувача %s видалено", ROUTING_KEY, user_id)


def consume(stop: threading.Event) -> None:
    """Працює в окремому потоці. Після збою брокера чи бази підключається знову."""
    while not stop.is_set():
        try:
            with pika.BlockingConnection(pika.URLParameters(config.RABBITMQ_URL)) as connection:
                channel = connection.channel()
                channel.exchange_declare(EXCHANGE, exchange_type="topic", durable=True)
                channel.queue_declare(QUEUE, durable=True)
                channel.queue_bind(QUEUE, EXCHANGE, ROUTING_KEY)
                channel.basic_consume(QUEUE, on_user_deleted)
                log.info("Слухаємо події %s", ROUTING_KEY)
                while not stop.is_set():
                    connection.process_data_events(time_limit=1)
        except (AMQPError, SQLAlchemyError, OSError) as error:
            log.warning("Події недоступні (%s), повтор за %s с", type(error).__name__, RETRY_SECONDS)
            stop.wait(RETRY_SECONDS)
