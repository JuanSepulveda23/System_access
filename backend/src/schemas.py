from pydantic import BaseModel, Field
from typing import Optional, List
from uuid import UUID
from datetime import datetime

class UserCreate(BaseModel):
    name: str
    employee_id: str
    consent_signed: bool = True
    age: Optional[int] = None
class UserOut(BaseModel):
    id: UUID
    name: str
    employee_id: str
    age: Optional[int] = None
    status: str
    consent_signed: bool
    created_at: datetime
    updated_at: datetime
    class Config:
        from_attributes = True

class EnrollEmbeddingIn(BaseModel):
    user_id: UUID
    # Embedding en base64-url (float32 bytes) para transporte seguro
    embedding_b64u: str
    version: float = 1.0
    dim: int = 512

class AccessEventIn(BaseModel):
    user_id: Optional[UUID] = None
    timestamp: Optional[datetime] = None
    result: str = Field(..., pattern="^(match|no_match|spoof_detected)$")
    score: Optional[float] = None
    device_id: Optional[str] = None

class AccessEventOut(BaseModel):
    id: UUID
    user_id: Optional[UUID]
    timestamp: datetime
    result: str
    score: Optional[float]
    device_id: Optional[str]
    class Config:
        from_attributes = True

class BundleMeta(BaseModel):
    bundle_name: str
    created_at: datetime
    signature_b64u: str
    public_key_b64u: str
    count_embeddings: int
    dim: int
    version: float

