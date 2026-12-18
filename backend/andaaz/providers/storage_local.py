"""Local filesystem storage provider (offline/fallback)."""

from __future__ import annotations

import shutil
from pathlib import Path

from andaaz.logging_conf import get_logger

logger = get_logger("providers.storage_local")


class LocalStorageProvider:
    """Store job artifacts under a local data directory."""

    name = "local"

    def __init__(self, base_dir: Path) -> None:
        self.base_dir = base_dir / "storage"
        self.base_dir.mkdir(parents=True, exist_ok=True)

    def _target(self, key: str) -> Path:
        path = self.base_dir / key
        path.parent.mkdir(parents=True, exist_ok=True)
        return path

    def upload_bytes(
        self,
        data: bytes,
        key: str,
        content_type: str = "application/octet-stream",  # noqa: ARG002 - StorageProvider signature
    ) -> str:
        target = self._target(key)
        target.write_bytes(data)
        logger.info(
            "local_put_object",
            extra={"provider": self.name, "extra_data": {"key": key, "bytes": len(data)}},
        )
        return target.resolve().as_uri()

    def upload_file(self, local_path: Path, key: str) -> str:
        target = self._target(key)
        shutil.copy2(local_path, target)
        return target.resolve().as_uri()

    def get_bytes(self, key: str) -> bytes:
        return (self.base_dir / key).read_bytes()
