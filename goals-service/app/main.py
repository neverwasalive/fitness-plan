"""Сервіс управління цілями (пункт 7.b)."""

import threading
import uuid
from contextlib import asynccontextmanager
from datetime import date

from fastapi import FastAPI, HTTPException
from sqlalchemy import select, text

from . import config, events, metrics
from .auth import UserId
from .db import Db, engine
from .models import Base, Goal
from .schemas import GoalIn, GoalOut, Horizon, Status, StatusIn


@asynccontextmanager
async def lifespan(_: FastAPI):
    Base.metadata.create_all(engine)
    stop = threading.Event()
    consumer = threading.Thread(target=events.consume, args=(stop,), daemon=True)
    consumer.start()
    yield
    stop.set()
    consumer.join(timeout=5)


app = FastAPI(
    title="Фітнес-план: сервіс управління цілями",
    lifespan=lifespan,
    docs_url="/api/goals/docs",
    openapi_url="/api/goals/openapi.json",
    redoc_url=None,
)
metrics.setup(app)


def apply(goal: Goal, data: GoalIn) -> None:
    """Записує налаштування в ціль і визначає, коротко- чи довгострокова вона."""
    duration = data.deadline - goal.start_date
    if duration.days <= 0:
        raise HTTPException(422, "deadline_too_early")
    if duration > config.DEADLINE_MAX:
        raise HTTPException(422, "deadline_too_late")
    for field, value in data.model_dump().items():
        setattr(goal, field, value)
    goal.horizon = "short" if duration <= config.SHORT_TERM_MAX else "long"


def find_goal(db: Db, user_id: uuid.UUID, goal_id: uuid.UUID) -> Goal:
    goal = db.scalar(select(Goal).where(Goal.id == goal_id, Goal.user_id == user_id))
    if goal is None:
        # Чужа ціль дає таку саму відповідь, щоб не видавати, що вона існує.
        raise HTTPException(404, "goal_not_found")
    return goal


@app.post("/api/goals", status_code=201, tags=["goals"], response_model=GoalOut)
def create_goal(data: GoalIn, user_id: UserId, db: Db):
    goal = Goal(user_id=user_id, start_date=date.today())
    apply(goal, data)
    db.add(goal)
    db.commit()
    db.refresh(goal)
    return goal


@app.get("/api/goals", tags=["goals"], response_model=list[GoalOut])
def list_goals(
    user_id: UserId, db: Db, horizon: Horizon | None = None, status: Status | None = None
):
    query = select(Goal).where(Goal.user_id == user_id)
    if horizon:
        query = query.where(Goal.horizon == horizon)
    if status:
        query = query.where(Goal.status == status)
    return db.scalars(query.order_by(Goal.deadline, Goal.created_at)).all()


@app.get("/api/goals/{goal_id}", tags=["goals"], response_model=GoalOut)
def get_goal(goal_id: uuid.UUID, user_id: UserId, db: Db):
    return find_goal(db, user_id, goal_id)


@app.put("/api/goals/{goal_id}", tags=["goals"], response_model=GoalOut)
def update_goal(goal_id: uuid.UUID, data: GoalIn, user_id: UserId, db: Db):
    goal = find_goal(db, user_id, goal_id)
    apply(goal, data)
    db.commit()
    db.refresh(goal)
    return goal


@app.put("/api/goals/{goal_id}/status", tags=["goals"], response_model=GoalOut)
def set_status(goal_id: uuid.UUID, data: StatusIn, user_id: UserId, db: Db):
    goal = find_goal(db, user_id, goal_id)
    goal.status = data.status
    db.commit()
    db.refresh(goal)
    return goal


@app.delete("/api/goals/{goal_id}", status_code=204, tags=["goals"])
def delete_goal(goal_id: uuid.UUID, user_id: UserId, db: Db) -> None:
    db.delete(find_goal(db, user_id, goal_id))
    db.commit()


@app.get("/health", include_in_schema=False)
def health(db: Db) -> dict:
    db.execute(text("SELECT 1"))
    return {"status": "ok"}
