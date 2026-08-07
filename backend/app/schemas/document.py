import uuid

from pydantic import BaseModel


class DocumentResponse(BaseModel):
    id: uuid.UUID
    title: str
    filename: str
    content_type: str
    status: str

    model_config = {"from_attributes": True}


class DocumentUploadResponse(DocumentResponse):
    chunks_indexed: int
