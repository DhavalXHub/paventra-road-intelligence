"""
Storage abstraction supporting Local Disk and Persistent Cloud Object Storage (Supabase Storage).
Preserves local development workflows while ensuring uploaded files survive ephemeral container restarts.
"""
import logging
from pathlib import Path
from typing import Optional, Tuple
import aiofiles
import httpx

from app.core.config import settings

logger = logging.getLogger(__name__)


class StorageUnavailableError(RuntimeError):
    """Cloud storage was selected (STORAGE_BACKEND=supabase) but the upload failed.

    There is deliberately no silent fallback to local disk: a container's disk is ephemeral, so the file
    would be reported as saved and then disappear on the next restart."""


class StorageService:
    def __init__(self):
        self.backend = settings.STORAGE_BACKEND.lower()
        self.supabase_url = (settings.SUPABASE_URL or "").rstrip("/")
        self.supabase_key = settings.SUPABASE_KEY
        self.bucket_name = settings.SUPABASE_BUCKET_NAME

    def is_cloud_enabled(self) -> bool:
        return self.backend == "supabase" and bool(self.supabase_url and self.supabase_key)

    async def save_file(
        self,
        content: bytes,
        safe_filename: str,
        folder: str = "reports",
        content_type: str = "image/jpeg",
    ) -> Tuple[str, str]:
        """
        Saves the file to local disk (always, so OpenCV/YOLO can read it) and, with STORAGE_BACKEND=supabase,
        also uploads it to Supabase Object Storage; a failed upload raises StorageUnavailableError.
        Returns: (accessible_path_or_url, safe_filename)
        """
        # Always write locally so OpenCV/YOLO can read it directly from disk
        local_dir = Path(settings.UPLOAD_DIR) / folder
        local_dir.mkdir(parents=True, exist_ok=True)
        local_file_path = local_dir / safe_filename
        async with aiofiles.open(local_file_path, "wb") as f:
            await f.write(content)

        # Cloud storage selected: the upload must succeed, or the request fails (no silent local fallback)
        if self.is_cloud_enabled():
            try:
                cloud_url = await self._upload_to_supabase(
                    content=content,
                    safe_filename=safe_filename,
                    folder=folder,
                    content_type=content_type,
                )
            except Exception as e:
                logger.error("Failed to upload to Supabase Storage: %s", e)
                raise StorageUnavailableError("File storage is temporarily unavailable") from e
            if not cloud_url:
                raise StorageUnavailableError("File storage is temporarily unavailable")
            return cloud_url, safe_filename

        return str(local_file_path), safe_filename

    async def _upload_to_supabase(
        self,
        content: bytes,
        safe_filename: str,
        folder: str,
        content_type: str,
    ) -> Optional[str]:
        target_path = f"{folder}/{safe_filename}"
        url = f"{self.supabase_url}/storage/v1/object/{self.bucket_name}/{target_path}"
        headers = {
            "Authorization": f"Bearer {self.supabase_key}",
            "apiKey": self.supabase_key,
            "Content-Type": content_type,
            "x-upsert": "true",
        }

        async with httpx.AsyncClient(timeout=30.0) as client:
            resp = await client.post(url, content=content, headers=headers)
            if resp.status_code in (200, 201):
                public_url = f"{self.supabase_url}/storage/v1/object/public/{self.bucket_name}/{target_path}"
                logger.info("Successfully persisted image to Supabase Storage: %s", public_url)
                return public_url
            else:
                logger.warning("Supabase storage upload returned status %d: %s", resp.status_code, resp.text)
                return None

    def get_public_url(self, filename: str, folder: str = "reports") -> str:
        """Returns public URL for an asset (kept for local/Supabase URL formatting)."""
        if self.is_cloud_enabled():
            return f"{self.supabase_url}/storage/v1/object/public/{self.bucket_name}/{folder}/{filename}"
        return f"/uploads/{folder}/{filename}"

    def get_asset_url(self, filename: str, folder: str = "reports") -> str:
        """Returns the URL clients should load: signed private API URL when public /uploads is off."""
        if self.is_cloud_enabled():
            return f"{self.supabase_url}/storage/v1/object/public/{self.bucket_name}/{folder}/{filename}"
        if settings.effective_public_uploads_enabled:
            return f"/uploads/{folder}/{filename}"
        from app.core.media_signing import is_safe_media_target, sign_media_path
        if is_safe_media_target(folder, filename):
            return sign_media_path(folder, filename)
        return f"/api/v1/media/{folder}/{filename}"

    async def delete_file(self, file_path: Optional[str], folder: str, filename: str) -> tuple[bool, Optional[str]]:
        """Delete a stored media file cleanly from local disk and (if configured) Supabase Storage.

        Returns ``(ok, detail)``. Missing files are treated as cleaned up so retries are safe.
        Never raises: callers must inspect ``ok`` and report partial failures honestly.
        """
        from app.core.media_signing import resolve_safe_media_file

        local_ok = True
        local_detail: Optional[str] = None
        target = resolve_safe_media_file(folder, filename)
        if target is None:
            return False, "invalid_media_path"
        try:
            if target.exists():
                target.unlink()
                local_detail = "deleted"
            else:
                local_detail = "already_missing"
        except OSError as exc:
            logger.error("Failed to remove local media file %s/%s: %s", folder, filename, exc)
            local_ok = False
            local_detail = "local_delete_failed"

        if self.is_cloud_enabled() and file_path and file_path.startswith(("http://", "https://")):
            object_url = f"{self.supabase_url}/storage/v1/object/{self.bucket_name}/{folder}/{filename}"
            headers = {
                "Authorization": f"Bearer {self.supabase_key}",
                "apiKey": self.supabase_key,
            }
            try:
                async with httpx.AsyncClient(timeout=20.0) as client:
                    resp = await client.delete(object_url, headers=headers)
                if resp.status_code in (200, 204, 404):
                    return local_ok, local_detail
                logger.warning("Supabase storage delete returned status %d for %s/%s", resp.status_code, folder, filename)
                return False, f"cloud_delete_status_{resp.status_code}"
            except Exception as exc:
                logger.error("Supabase storage delete failed for %s/%s: %s", folder, filename, exc)
                return False, "cloud_delete_failed"

        return local_ok, local_detail


storage_service = StorageService()
