import uuid
from datetime import datetime

from pydantic import BaseModel, Field

# Deliberately not pydantic.EmailStr — that requires the `email-validator`
# extra dependency, and this project keeps its dependency list minimal. A
# simple shape check is enough here: the real proof an address works is
# whether login with it succeeds, not RFC-5322 conformance.
EMAIL_PATTERN = r"^[^@\s]+@[^@\s]+\.[^@\s]+$"


class AdminLoginRequest(BaseModel):
    email: str = Field(min_length=3, max_length=254, pattern=EMAIL_PATTERN)
    password: str = Field(min_length=8, max_length=200)


class AdminCreateRequest(BaseModel):
    email: str = Field(min_length=3, max_length=254, pattern=EMAIL_PATTERN)
    password: str = Field(min_length=8, max_length=200)


class AdminPasswordResetRequest(BaseModel):
    new_password: str = Field(min_length=8, max_length=200)


class AdminUserResponse(BaseModel):
    id: uuid.UUID
    email: str
    created_at: datetime

    model_config = {"from_attributes": True}
