from __future__ import annotations

import hashlib
import mimetypes
import uuid
from pathlib import Path
from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import Settings, get_settings
from app.core.errors import AppError
from app.models.media import MediaAsset

ALLOWED_MIME_PREFIXES = ("image/", "video/")
MAX_UPLOAD_BYTES = 50 * 1024 * 1024


class MediaService:
    """Unified media abstraction supporting local filesystem (dev) and S3/MinIO/OSS/R2 (prod)."""

    def __init__(self, db: AsyncSession, settings: Settings | None = None) -> None:
        self.db = db
        self.settings = settings or get_settings()

    async def store_upload(
        self,
        *,
        filename: str,
        content_type: str,
        data: bytes,
        uploaded_by: uuid.UUID | None = None,
    ) -> MediaAsset:
        if not data or len(data) > MAX_UPLOAD_BYTES:
            raise AppError("INVALID_FILE_SIZE", "文件为空或超过 50MB 限制", status_code=400)
        if not content_type.startswith(ALLOWED_MIME_PREFIXES):
            raise AppError("UNSUPPORTED_MEDIA_TYPE", "仅支持图片或视频文件", status_code=400)

        ext = Path(filename).suffix.lower() or (mimetypes.guess_extension(content_type) or "")
        digest = hashlib.sha256(data).hexdigest()
        media_type = "video" if content_type.startswith("video/") else "image"
        object_key = f"{media_type}s/{digest[:2]}/{digest[:16]}{ext}"

        existing = (
            await self.db.execute(
                select(MediaAsset).where(MediaAsset.object_key == object_key)
            )
        ).scalar_one_or_none()
        if existing is not None:
            return existing

        if self.settings.media_storage_driver == "s3":
            public_url = self._upload_s3(object_key, content_type, data)
            bucket = self.settings.s3_bucket_name
        else:
            public_url = self._upload_local(object_key, data)
            bucket = "local"

        asset = MediaAsset(
            storage_driver=self.settings.media_storage_driver,
            bucket=bucket,
            object_key=object_key,
            public_url=public_url,
            mime_type=content_type,
            media_type=media_type,
            byte_size=len(data),
            sha256=digest,
            uploaded_by=uploaded_by,
            status="ready",
        )
        self.db.add(asset)
        await self.db.commit()
        await self.db.refresh(asset)
        return asset

    def _upload_local(self, object_key: str, data: bytes) -> str:
        root = Path(self.settings.media_local_root)
        target = root / object_key
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(data)
        base = self.settings.media_public_base_url.rstrip("/")
        return f"{base}/{object_key}"

    def _upload_s3(self, object_key: str, content_type: str, data: bytes) -> str:
        import boto3

        client: Any = boto3.client(
            "s3",
            endpoint_url=self.settings.s3_endpoint_url or None,
            aws_access_key_id=self.settings.s3_access_key_id,
            aws_secret_access_key=self.settings.s3_secret_access_key,
            region_name=self.settings.s3_region,
        )
        client.put_object(
            Bucket=self.settings.s3_bucket_name,
            Key=object_key,
            Body=data,
            ContentType=content_type,
        )
        base = self.settings.media_public_base_url.rstrip("/")
        return f"{base}/{object_key}"
