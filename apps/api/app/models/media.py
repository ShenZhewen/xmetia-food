from __future__ import annotations

import uuid
from datetime import datetime

from sqlalchemy import (
    BigInteger,
    CheckConstraint,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
    func,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import GUID, Base, UUIDPrimaryKeyMixin, utcnow


class MediaAsset(UUIDPrimaryKeyMixin, Base):
    __tablename__ = "media_assets"
    __table_args__ = (
        CheckConstraint("storage_driver IN ('local', 's3')", name="media_storage_driver"),
        CheckConstraint("media_type IN ('image', 'video')", name="media_type"),
        CheckConstraint("status IN ('pending', 'ready', 'deleted')", name="media_status"),
    )

    storage_driver: Mapped[str] = mapped_column(String(16), nullable=False, default="local")
    bucket: Mapped[str] = mapped_column(String(128), nullable=False, default="")
    object_key: Mapped[str] = mapped_column(String(512), nullable=False, unique=True)
    public_url: Mapped[str] = mapped_column(Text, nullable=False)
    mime_type: Mapped[str] = mapped_column(String(128), nullable=False)
    media_type: Mapped[str] = mapped_column(String(16), nullable=False, default="image")
    byte_size: Mapped[int] = mapped_column(BigInteger, nullable=False, default=0)
    width: Mapped[int | None] = mapped_column(Integer, nullable=True)
    height: Mapped[int | None] = mapped_column(Integer, nullable=True)
    duration_seconds: Mapped[int | None] = mapped_column(Integer, nullable=True)
    sha256: Mapped[str | None] = mapped_column(String(64), nullable=True, index=True)
    uploaded_by: Mapped[uuid.UUID | None] = mapped_column(
        GUID(), ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
    status: Mapped[str] = mapped_column(String(16), nullable=False, default="ready")
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utcnow, server_default=func.now()
    )


class EntityMedia(UUIDPrimaryKeyMixin, Base):
    __tablename__ = "entity_media"
    __table_args__ = (
        CheckConstraint("entity_type IN ('dish', 'recipe', 'recipe_step')", name="em_entity_type"),
        CheckConstraint("role IN ('cover', 'step', 'video', 'gallery')", name="em_role"),
        Index("ix_entity_media_lookup", "entity_type", "entity_id", "role", "sort_order"),
    )

    entity_type: Mapped[str] = mapped_column(String(32), nullable=False)
    entity_id: Mapped[uuid.UUID] = mapped_column(GUID(), nullable=False)
    media_id: Mapped[uuid.UUID] = mapped_column(
        GUID(), ForeignKey("media_assets.id", ondelete="CASCADE"), nullable=False
    )
    role: Mapped[str] = mapped_column(String(16), nullable=False, default="gallery")
    sort_order: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utcnow, server_default=func.now()
    )
