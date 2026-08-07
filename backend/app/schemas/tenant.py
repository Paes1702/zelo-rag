import uuid

from pydantic import BaseModel


class TenantCreateRequest(BaseModel):
    name: str


class TenantCreateResponse(BaseModel):
    tenant_id: uuid.UUID
    public_key: str
    admin_key: str


class TenantConfigResponse(BaseModel):
    id: uuid.UUID
    name: str
    system_prompt: str
    assistant_name: str
    llm_model: str
    temperature: float
    top_k: int
    chunk_size: int
    chunk_overlap: int
    min_score: float
    fallback_message: str

    model_config = {"from_attributes": True}


class TenantConfigUpdate(BaseModel):
    system_prompt: str | None = None
    assistant_name: str | None = None
    llm_model: str | None = None
    temperature: float | None = None
    top_k: int | None = None
    chunk_size: int | None = None
    chunk_overlap: int | None = None
    min_score: float | None = None
    fallback_message: str | None = None
