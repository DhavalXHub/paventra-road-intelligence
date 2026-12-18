"""Upload validation helpers — reject invalid images without inventing content."""
from io import BytesIO
from pathlib import Path

from fastapi import HTTPException, UploadFile
from PIL import Image, UnidentifiedImageError

from app.core.config import settings

_IMAGE_FORMATS = {"JPEG": "image/jpeg", "PNG": "image/png", "WEBP": "image/webp"}
_VIDEO_EXTENSIONS = {".mp4", ".mov", ".avi"}
_ALLOWED_GPS_EXTENSIONS = {".json"}

# Guard against decompression-bomb images (e.g. tiny PNG expanding to gigabytes of RAM).
Image.MAX_IMAGE_PIXELS = settings.MAX_IMAGE_PIXELS


async def read_upload_bounded(upload_file: UploadFile, max_bytes: int, limit_mb_label: int) -> bytes:
    """Read at most ``max_bytes + 1`` bytes so oversized uploads are rejected without exhausting RAM."""
    data = await upload_file.read(max_bytes + 1)
    if len(data) > max_bytes:
        raise HTTPException(status_code=413, detail=f"File exceeds {limit_mb_label} MB limit")
    return data


def safe_upload_name(original: str | None, default_ext: str = ".jpg") -> str:
    """Return a random filename using only the original's suffix if it is allowed."""
    import secrets

    ext = Path(original or "").suffix.lower()
    allowed = {".jpg", ".jpeg", ".png", ".webp", ".mp4", ".mov", ".avi", ".json"}
    if ext not in allowed:
        ext = default_ext
    return f"{secrets.token_hex(16)}{ext}"


def validate_image_bytes(content: bytes) -> None:
    """Reject empty, corrupt, or undersized images. Does not alter pixels."""
    if not content:
        raise HTTPException(status_code=400, detail="Empty image file")
    try:
        with Image.open(BytesIO(content)) as img:
            img.verify()
    except (UnidentifiedImageError, OSError, ValueError, Image.DecompressionBombError):
        raise HTTPException(status_code=400, detail="Invalid, corrupt, or excessively large image")

    try:
        with Image.open(BytesIO(content)) as img:
            width, height = img.size
            fmt = (img.format or "").upper()
    except (UnidentifiedImageError, OSError, ValueError, Image.DecompressionBombError):
        raise HTTPException(status_code=400, detail="Invalid, corrupt, or excessively large image")

    if width < 10 or height < 10:
        raise HTTPException(status_code=400, detail="Image is too small to use as evidence")
    if width * height > settings.MAX_IMAGE_PIXELS:
        raise HTTPException(status_code=400, detail="Image resolution exceeds maximum allowed limit")
    if fmt not in _IMAGE_FORMATS:
        raise HTTPException(status_code=400, detail=f"Unsupported image format: {fmt or 'unknown'}")


def validate_inspection_media(filename: str | None, content_type: str | None, content: bytes) -> str:
    """Validate uploaded inspection media (video or image). Returns 'video' or 'images'."""
    if not content:
        raise HTTPException(status_code=400, detail="Uploaded inspection file is empty")
    ext = Path(filename or "").suffix.lower()
    ctype = (content_type or "").lower()
    if ext in _VIDEO_EXTENSIONS or ctype in set(settings.ALLOWED_VIDEO_TYPES):
        if ext not in _VIDEO_EXTENSIONS:
            raise HTTPException(status_code=400, detail="Unsupported video extension. Use MP4, MOV or AVI.")
        # Minimal container signature check (MP4/MOV ftyp box, AVI RIFF....AVI ).
        is_mp4_mov = len(content) >= 12 and content[4:8] in (b"ftyp", b"moov", b"wide", b"mdat")
        is_avi = len(content) >= 12 and content[:4] == b"RIFF" and content[8:12] == b"AVI "
        if not (is_mp4_mov or is_avi):
            raise HTTPException(status_code=400, detail="Invalid or corrupt video file signature")
        return "video"
    if ext in {".jpg", ".jpeg", ".png", ".webp"} or ctype in set(settings.ALLOWED_IMAGE_TYPES):
        validate_image_bytes(content)
        return "images"
    raise HTTPException(status_code=400, detail="Unsupported inspection media type. Use MP4, MOV, AVI, JPEG, PNG or WebP.")


def validate_gps_track_upload(filename: str | None, content: bytes) -> None:
    """Ensure optional GPS track upload is valid JSON with an allowed extension."""
    import json

    ext = Path(filename or "").suffix.lower()
    if ext and ext not in _ALLOWED_GPS_EXTENSIONS:
        raise HTTPException(status_code=400, detail="Unsupported GPS track format. Use JSON.")
    try:
        parsed = json.loads(content.decode("utf-8"))
    except (UnicodeDecodeError, ValueError):
        raise HTTPException(status_code=400, detail="GPS track file is not valid UTF-8 JSON")
    if not isinstance(parsed, (list, dict)):
        raise HTTPException(status_code=400, detail="GPS track JSON must be an array or object")


def enforce_upload_size(content: bytes, *, max_bytes: int | None = None) -> None:
    limit = max_bytes if max_bytes is not None else settings.max_upload_bytes
    if len(content) > limit:
        raise HTTPException(
            status_code=413,
            detail=f"File exceeds {settings.MAX_UPLOAD_SIZE_MB} MB limit",
        )
