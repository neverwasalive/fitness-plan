import uuid
from datetime import date
from typing import Annotated, Literal

from pydantic import (
    AfterValidator,
    BaseModel,
    ConfigDict,
    EmailStr,
    Field,
    StringConstraints,
)


def _check_birth_date(value: date) -> date:
    if not date(1900, 1, 1) <= value <= date.today():
        raise ValueError("birth_date is out of range")
    return value


Email = Annotated[EmailStr, AfterValidator(str.lower)]
NewPassword = Annotated[str, Field(min_length=10, max_length=128)]
# Для перевірки наявного пароля мінімум не потрібен, лише захист від гігантських рядків.
ExistingPassword = Annotated[str, Field(max_length=128)]
FullName = Annotated[
    str, StringConstraints(strip_whitespace=True, min_length=1, max_length=80)
]
BirthDate = Annotated[date, AfterValidator(_check_birth_date)]
Height = Annotated[int, Field(ge=100, le=250)]


class RegisterIn(BaseModel):
    email: Email
    password: NewPassword
    full_name: FullName


class LoginIn(BaseModel):
    email: Email
    password: ExistingPassword


class TokenOut(BaseModel):
    access_token: str
    token_type: Literal["bearer"] = "bearer"
    expires_in: int


class ProfileOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    email: str
    full_name: str
    birth_date: date | None
    sex: Literal["male", "female"] | None
    height_cm: int | None


class ProfilePatch(BaseModel):
    """Змінюються лише передані поля; null очищує необов'язкове поле."""

    model_config = ConfigDict(extra="forbid")

    full_name: FullName = ""
    birth_date: BirthDate | None = None
    sex: Literal["male", "female"] | None = None
    height_cm: Height | None = None


class PasswordChangeIn(BaseModel):
    current_password: ExistingPassword
    new_password: NewPassword


class DeleteAccountIn(BaseModel):
    password: ExistingPassword
