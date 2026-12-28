import uuid
from datetime import date, datetime

from sqlalchemy import DateTime, Numeric, String, func
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column


class Base(DeclarativeBase):
    pass


class Goal(Base):
    __tablename__ = "goals"

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    # Поле sub з токена. Зовнішнього ключа немає: користувачі живуть в іншій базі.
    user_id: Mapped[uuid.UUID] = mapped_column(index=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )

    title: Mapped[str] = mapped_column(String(80))
    type: Mapped[str] = mapped_column(String(20))
    workouts_per_week: Mapped[int]
    # Вага є лише в цілях «схуднення» та «набір маси».
    start_weight_kg: Mapped[float | None] = mapped_column(Numeric(4, 1, asdecimal=False))
    target_weight_kg: Mapped[float | None] = mapped_column(Numeric(4, 1, asdecimal=False))

    start_date: Mapped[date]
    deadline: Mapped[date]
    horizon: Mapped[str] = mapped_column(String(5))
    status: Mapped[str] = mapped_column(String(10), default="active")

    @property
    def weekly_change_kg(self) -> float | None:
        """Скільки кілограмів на тиждень треба втрачати (мінус) або набирати."""
        if self.start_weight_kg is None or self.target_weight_kg is None:
            return None
        weeks = (self.deadline - self.start_date).days / 7
        return round((self.target_weight_kg - self.start_weight_kg) / weeks, 2)
