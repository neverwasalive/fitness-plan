import uuid
from datetime import date, datetime

from sqlalchemy import DateTime, ForeignKey, String, func
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column


class Base(DeclarativeBase):
    pass


class User(Base):
    __tablename__ = "users"

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    email: Mapped[str] = mapped_column(String(254), unique=True)
    password_hash: Mapped[str] = mapped_column(String(255))
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )

    # Профіль. Вага та обхвати тіла сюди не входять: ними володіє сервіс
    # аналітики фізичної форми (7.c).
    full_name: Mapped[str] = mapped_column(String(80))
    birth_date: Mapped[date | None]
    sex: Mapped[str | None] = mapped_column(String(6))
    height_cm: Mapped[int | None]


class LoginSession(Base):
    """Один вхід на одному пристрої. Вихід видаляє рядок."""

    __tablename__ = "sessions"

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    user_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), index=True
    )
    # У базі лише хеші: витік таблиці не дає змоги увійти.
    refresh_hash: Mapped[str] = mapped_column(String(64))
    previous_hash: Mapped[str | None] = mapped_column(String(64))
    rotated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))


class OutboxEvent(Base):
    """Подія, яку ще не передали в RabbitMQ. Після передачі рядок видаляється."""

    __tablename__ = "outbox"

    id: Mapped[int] = mapped_column(primary_key=True)
    routing_key: Mapped[str] = mapped_column(String(50))
    body: Mapped[str] = mapped_column(String(500))
