from sqlalchemy import Column, String, Boolean, DateTime, Float, ForeignKey, LargeBinary, Integer
from sqlalchemy.dialects.postgresql import UUID, ARRAY
from sqlalchemy.orm import relationship, Mapped, mapped_column
from datetime import datetime
import uuid
from .db import Base

class User(Base):
    __tablename__ = "users"
    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    name = Column(String, nullable=False)
    employee_id = Column(String, unique=True, nullable=False)
    status = Column(String, default="active")  # active|inactive
    consent_signed = Column(Boolean, default=False)
    created_at = Column(DateTime, default=datetime.utcnow)
    updated_at = Column(DateTime, default=datetime.utcnow)
    age = Column(Integer, nullable=True)
    embeddings = relationship("Embedding", back_populates="user", cascade="all, delete-orphan")

class Embedding(Base):
    __tablename__ = "embeddings"
    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    user_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("users.id", ondelete="CASCADE"))
    # Guardamos como binary float32 (np.tobytes) para ahorrar espacio
    vector = Column(LargeBinary, nullable=False)
    dim = Column(Float, default=512)
    version = Column(Float, default=1.0)
    created_at = Column(DateTime, default=datetime.utcnow)

    user = relationship("User", back_populates="embeddings")

class AccessEvent(Base):
    __tablename__ = "access_events"
    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    user_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), ForeignKey("users.id"), nullable=True)
    timestamp = Column(DateTime, default=datetime.utcnow)
    result = Column(String, nullable=False)  # match | no_match | spoof_detected
    score = Column(Float, nullable=True)
    device_id = Column(String, nullable=True)
    # no almacenamos imágenes; solo metadatos y score

