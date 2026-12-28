"""Події для інших сервісів через RabbitMQ.

Подію спершу записуємо у власну базу в тій самій транзакції, що й зміну даних
(патерн transactional outbox), а окремий потік передає її брокеру. Тому вона не
загубиться, навіть якщо RabbitMQ у цей момент не працює."""

import json
import logging
import threading
import uuid

import pika
from pika.exceptions import AMQPError
from sqlalchemy import select
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from . import config
from .db import make_db
from .models import OutboxEvent

EXCHANGE = "fitness.events"
POLL_SECONDS = 2
RETRY_SECONDS = 5

log = logging.getLogger("uvicorn.error")


def user_deleted(db: Session, user_id: uuid.UUID) -> None:
    db.add(OutboxEvent(routing_key="user.deleted", body=json.dumps({"user_id": str(user_id)})))


def send_pending(channel) -> None:
    with make_db.begin() as db:
        query = select(OutboxEvent).order_by(OutboxEvent.id).with_for_update(skip_locked=True)
        for event in db.scalars(query).all():
            # Якщо черги ще немає або брокер не підтвердив отримання, тут буде
            # виняток, і подія лишиться в базі до наступної спроби.
            channel.basic_publish(
                EXCHANGE,
                event.routing_key,
                event.body.encode(),
                pika.BasicProperties(
                    content_type="application/json",
                    delivery_mode=pika.DeliveryMode.Persistent,
                ),
                mandatory=True,
            )
            db.delete(event)


def publish(stop: threading.Event) -> None:
    """Працює в окремому потоці. Після збою брокера чи бази підключається знову."""
    while not stop.is_set():
        try:
            with pika.BlockingConnection(pika.URLParameters(config.RABBITMQ_URL)) as connection:
                channel = connection.channel()
                channel.confirm_delivery()
                channel.exchange_declare(EXCHANGE, exchange_type="topic", durable=True)
                log.info("Підключено до RabbitMQ")
                while not stop.is_set():
                    send_pending(channel)
                    connection.process_data_events(time_limit=POLL_SECONDS)
        except (AMQPError, SQLAlchemyError, OSError) as error:
            log.warning("Події не надсилаються (%s), повтор за %s с", type(error).__name__, RETRY_SECONDS)
            stop.wait(RETRY_SECONDS)
