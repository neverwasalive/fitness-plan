import uuid
from datetime import date
from decimal import Decimal
from typing import Annotated, Literal, Self

from pydantic import BaseModel, ConfigDict, Field, StringConstraints, model_validator

GoalType = Literal["lose_weight", "gain_muscle", "maintain_health"]
Horizon = Literal["short", "long"]
Status = Literal["active", "achieved"]

Title = Annotated[
    str, StringConstraints(strip_whitespace=True, min_length=1, max_length=80)
]
Weight = Annotated[Decimal, Field(ge=20, le=400, decimal_places=1)]


class GoalIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    title: Title
    type: GoalType
    workouts_per_week: Annotated[int, Field(ge=1, le=7)]
    deadline: date
    start_weight_kg: Weight | None = None
    target_weight_kg: Weight | None = None

    @model_validator(mode="after")
    def check_weight(self) -> Self:
        start, target = self.start_weight_kg, self.target_weight_kg
        if self.type == "maintain_health":
            if start is not None or target is not None:
                raise ValueError("weight is not used for maintain_health")
            return self
        if start is None or target is None:
            raise ValueError("start_weight_kg and target_weight_kg are required")
        if self.type == "lose_weight" and target >= start:
            raise ValueError("target weight must be lower than start weight")
        if self.type == "gain_muscle" and target <= start:
            raise ValueError("target weight must be higher than start weight")
        return self


class StatusIn(BaseModel):
    status: Status


class GoalOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    title: str
    type: GoalType
    workouts_per_week: int
    start_weight_kg: float | None
    target_weight_kg: float | None
    weekly_change_kg: float | None
    start_date: date
    deadline: date
    horizon: Horizon
    status: Status
