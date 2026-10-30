"""File storage backends for uploaded documents and images."""

from pathlib import Path
from typing import Protocol

import httpx

from app import config


class StorageError(Exception):
    pass


class FileNotFound(StorageError):
    pass


class Storage(Protocol):
    def save(self, key: str, data: bytes, content_type: str) -> None: ...
    def load(self, key: str) -> tuple[bytes, str]: ...


_EXT_TYPES = {
    ".pdf": "application/pdf",
    ".jpg": "image/jpeg",
    ".png": "image/png",
}


class LocalStorage:
    def __init__(self, root: str):
        self.root = Path(root).resolve()

    def _path(self, key: str) -> Path:
        path = (self.root / key).resolve()
        if self.root not in path.parents:
            raise StorageError("invalid key")
        return path

    def save(self, key: str, data: bytes, content_type: str) -> None:
        path = self._path(key)
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(data)

    def load(self, key: str) -> tuple[bytes, str]:
        path = self._path(key)
        if not path.is_file():
            raise FileNotFound(key)
        return path.read_bytes(), _EXT_TYPES.get(path.suffix, "application/octet-stream")


class SupabaseStorage:
    """Private Supabase Storage bucket, accessed with the service key.

    The service key must only ever live in backend environment variables.
    """

    def __init__(self, url: str, service_key: str, bucket: str, client: httpx.Client | None = None):
        self.base = f"{url}/storage/v1/object"
        self.bucket = bucket
        self.client = client or httpx.Client(timeout=30)
        self.headers = {"Authorization": f"Bearer {service_key}", "apikey": service_key}

    def save(self, key: str, data: bytes, content_type: str) -> None:
        response = self.client.post(
            f"{self.base}/{self.bucket}/{key}",
            content=data,
            headers={**self.headers, "Content-Type": content_type, "x-upsert": "false"},
        )
        if response.status_code >= 300:
            raise StorageError(f"storage upload failed ({response.status_code})")

    def load(self, key: str) -> tuple[bytes, str]:
        response = self.client.get(
            f"{self.base}/authenticated/{self.bucket}/{key}", headers=self.headers
        )
        if response.status_code == 404:
            raise FileNotFound(key)
        if response.status_code >= 300:
            raise StorageError(f"storage download failed ({response.status_code})")
        return response.content, response.headers.get("content-type", "application/octet-stream")


def get_storage() -> Storage:
    if config.STORAGE_BACKEND == "supabase":
        if not (config.SUPABASE_URL and config.SUPABASE_SERVICE_KEY):
            raise StorageError("Supabase storage is not configured")
        return SupabaseStorage(
            config.SUPABASE_URL, config.SUPABASE_SERVICE_KEY, config.SUPABASE_BUCKET
        )
    return LocalStorage(config.UPLOAD_DIR)
