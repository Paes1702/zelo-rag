import uuid
from datetime import datetime

from pydantic import BaseModel, Field, field_validator

# Deliberately not pydantic.EmailStr — that requires the `email-validator`
# extra dependency, and this project keeps its dependency list minimal. A
# simple shape check is enough here: the real proof an address works is
# whether login with it succeeds, not RFC-5322 conformance.
EMAIL_PATTERN = r"^[^@\s]+@[^@\s]+\.[^@\s]+$"


class AdminLoginRequest(BaseModel):
    email: str = Field(min_length=3, max_length=254, pattern=EMAIL_PATTERN)
    password: str = Field(min_length=8, max_length=200)

    @field_validator("email", mode="before")
    @classmethod
    def normalize_email(cls, value: object) -> object:
        # Lowercase + strip so `Dono@Acme.com` and `dono@acme.com` are always
        # the same row/lookup — on Postgres these are otherwise two distinct
        # values, breaking both duplicate-email checks and login for an admin
        # who registered mixed-case but types lowercase later. Runs
        # `mode="before"` (ahead of the pattern/length constraints) so
        # surrounding whitespace doesn't itself trip EMAIL_PATTERN. Non-str
        # input is passed through unchanged and left for Pydantic's normal
        # type validation to reject with a clean 422.
        return value.strip().lower() if isinstance(value, str) else value


class AdminCreateRequest(BaseModel):
    email: str = Field(min_length=3, max_length=254, pattern=EMAIL_PATTERN)
    password: str = Field(min_length=8, max_length=200)

    @field_validator("email", mode="before")
    @classmethod
    def normalize_email(cls, value: object) -> object:
        return value.strip().lower() if isinstance(value, str) else value


class AdminPasswordResetRequest(BaseModel):
    new_password: str = Field(min_length=8, max_length=200)


class AdminUserResponse(BaseModel):
    id: uuid.UUID
    email: str
    created_at: datetime

    model_config = {"from_attributes": True}
