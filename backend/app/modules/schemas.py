from typing import Annotated, Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, EmailStr, Field, field_validator

Password = Annotated[str, Field(min_length=12, max_length=256)]
Name = Annotated[str, Field(min_length=1, max_length=100)]


class Input(BaseModel):
    model_config = ConfigDict(extra="forbid")


class Email(Input):
    email: EmailStr

    @field_validator("email")
    @classmethod
    def normalize(cls, v):
        return v.lower()


class Login(Email):
    password: str = Field(max_length=256)


class Register(Email):
    password: Password
    name: Name
    phone: str | None = Field(None, max_length=24)
    school: str
    role: Literal["student", "parent"]


class Link(Input):
    token: str = Field(min_length=1, max_length=128)


class Reset(Link):
    password: Password


class Accept(Link):
    name: Name | None = None
    password: Password | None = None


class Invitation(Email):
    school_id: UUID
    role: Literal["student", "parent", "instructor", "office", "admin"]


class Preview(Link):
    kind: Literal["invite", "verify", "reset"]


class Preferences(Input):
    theme: Literal["system", "light", "dark"] | None = None
    school_id: UUID | None = None
