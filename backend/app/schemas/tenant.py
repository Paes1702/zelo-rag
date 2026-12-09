import uuid

from pydantic import BaseModel, Field, field_validator

# Shared bounds, so the config schema and anything else validating tenant
# settings cannot drift apart.
#
# min_score guards the anti-hallucination threshold: cosine similarity is in
# [0, 1], and a negative threshold would let every chunk "pass", silently
# disabling the fallback the whole design depends on.
MIN_SCORE_BOUNDS = {"ge": 0.0, "le": 1.0}
# chunk_text advances by (chunk_size - chunk_overlap) per iteration, so an
# overlap close to the size produces roughly one chunk per byte of a document —
# a CPU/memory bomb reachable from an otherwise valid admin request.
CHUNK_SIZE_BOUNDS = {"ge": 100, "le": 4000}
CHUNK_OVERLAP_BOUNDS = {"ge": 0, "le": 1000}
TOP_K_BOUNDS = {"ge": 1, "le": 20}
TEMPERATURE_BOUNDS = {"ge": 0.0, "le": 2.0}


class TenantCreateRequest(BaseModel):
    name: str = Field(min_length=1, max_length=200)
    admin_email: str = Field(min_length=3, max_length=254, pattern=r"^[^@\s]+@[^@\s]+\.[^@\s]+$")
    admin_password: str = Field(min_length=8, max_length=200)

    @field_validator("admin_email", mode="before")
    @classmethod
    def normalize_admin_email(cls, value: object) -> object:
        # Same rationale as AdminLoginRequest/AdminCreateRequest's
        # normalize_email: lowercase + strip (before the pattern/length
        # constraints run) so email case never causes a duplicate-detection
        # miss or a login mismatch.
        return value.strip().lower() if isinstance(value, str) else value


class TenantCreateResponse(BaseModel):
    tenant_id: uuid.UUID
    public_key: str
    admin_email: str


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
    bot_scope: str

    model_config = {"from_attributes": True}


class TenantPublicKeyResponse(BaseModel):
    # Only ever returned from the rotate endpoint, right after generation —
    # like public_key_hash, the raw key is never persisted or retrievable
    # again afterwards, so this is the one moment the caller can see/copy it.
    public_key: str


class TenantConfigUpdate(BaseModel):
    system_prompt: str | None = Field(default=None, min_length=1, max_length=8000)
    assistant_name: str | None = Field(default=None, min_length=1, max_length=100)
    llm_model: str | None = Field(default=None, min_length=1, max_length=200)
    temperature: float | None = Field(default=None, **TEMPERATURE_BOUNDS)
    top_k: int | None = Field(default=None, **TOP_K_BOUNDS)
    chunk_size: int | None = Field(default=None, **CHUNK_SIZE_BOUNDS)
    chunk_overlap: int | None = Field(default=None, **CHUNK_OVERLAP_BOUNDS)
    min_score: float | None = Field(default=None, **MIN_SCORE_BOUNDS)
    fallback_message: str | None = Field(default=None, min_length=1, max_length=2000)
    bot_scope: str | None = Field(default=None, max_length=4000)
