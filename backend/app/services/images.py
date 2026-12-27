from __future__ import annotations

import asyncio
import io
import uuid

from PIL import Image, ImageOps, UnidentifiedImageError

from app.config import Settings
from app.core.errors import AppError

MAX_UPLOAD_BYTES = 8 * 1024 * 1024
ALLOWED_CONTENT_TYPES = {"image/jpeg", "image/jpg", "image/png", "image/webp"}


def process_image_bytes(
    data: bytes,
    *,
    content_type: str | None,
    max_dimension: int = 1024,
) -> bytes:
    if not data:
        raise AppError(400, "invalid_image", "Image file is empty")
    if len(data) > MAX_UPLOAD_BYTES:
        raise AppError(413, "file_too_large", "Image must be 8 MB or smaller")
    if content_type:
        kind = content_type.split(";")[0].strip().lower()
        if kind not in ALLOWED_CONTENT_TYPES:
            raise AppError(400, "invalid_image", "Unsupported image type. Use JPEG, PNG or WebP.")

    try:
        with Image.open(io.BytesIO(data)) as probe:
            probe.verify()
        with Image.open(io.BytesIO(data)) as img:
            img = ImageOps.exif_transpose(img)
            if img.mode not in ("RGB", "RGBA"):
                has_alpha = "A" in img.getbands() or "transparency" in img.info
                img = img.convert("RGBA" if has_alpha else "RGB")
            img.thumbnail((max_dimension, max_dimension), Image.LANCZOS)
            out = io.BytesIO()
            img.save(out, format="WEBP", quality=85, method=4)
            return out.getvalue()
    except (UnidentifiedImageError, OSError, ValueError):
        raise AppError(400, "invalid_image", "Could not read image file")


async def save_image_upload(
    settings: Settings,
    *,
    subdir: str,
    data: bytes,
    content_type: str | None,
    max_dimension: int = 1024,
) -> tuple[str, str]:
    """Validate/re-encode an uploaded image and store it locally.

    Returns (relative_path, absolute_url). Storage is abstracted behind this
    helper so it can be swapped for S3-compatible storage later.
    """
    processed = await asyncio.to_thread(
        process_image_bytes,
        data,
        content_type=content_type,
        max_dimension=max_dimension,
    )
    clean_subdir = subdir.strip("/")
    filename = f"{uuid.uuid4().hex}.webp"
    relative = f"{clean_subdir}/{filename}"
    target = settings.resolved_uploads_dir / relative
    target.parent.mkdir(parents=True, exist_ok=True)
    await asyncio.to_thread(target.write_bytes, processed)
    url = f"{settings.public_base_url_clean}/uploads/{relative}"
    return relative, url
