"""Object storage abstraction. LocalStorage for development; an S3 implementation can be dropped
in behind the same interface. Keys are always `{user_id}/{uuid}.webp` — never user-supplied."""

from __future__ import annotations

import shutil
from pathlib import Path
from typing import Protocol

import anyio


class Storage(Protocol):
    async def put(self, key: str, data: bytes) -> None: ...
    async def get(self, key: str) -> bytes: ...
    async def delete(self, key: str) -> None: ...
    async def delete_prefix(self, prefix: str) -> None: ...


class LocalStorage:
    def __init__(self, root: str | Path) -> None:
        self.root = Path(root).resolve()
        self.root.mkdir(parents=True, exist_ok=True)

    def _path(self, key: str) -> Path:
        p = (self.root / key).resolve()
        if not p.is_relative_to(self.root):
            raise ValueError("invalid storage key")
        return p

    async def put(self, key: str, data: bytes) -> None:
        p = self._path(key)

        def _write() -> None:
            p.parent.mkdir(parents=True, exist_ok=True)
            tmp = p.with_suffix(p.suffix + ".tmp")
            tmp.write_bytes(data)
            tmp.replace(p)

        await anyio.to_thread.run_sync(_write)

    async def get(self, key: str) -> bytes:
        return await anyio.to_thread.run_sync(self._path(key).read_bytes)

    async def delete(self, key: str) -> None:
        await anyio.to_thread.run_sync(lambda: self._path(key).unlink(missing_ok=True))

    async def delete_prefix(self, prefix: str) -> None:
        p = self._path(prefix)
        if p == self.root:
            raise ValueError("refusing to delete storage root")
        await anyio.to_thread.run_sync(lambda: shutil.rmtree(p, ignore_errors=True))


_storage: Storage | None = None


def get_storage() -> Storage:
    global _storage
    if _storage is None:
        from app.core.config import get_settings

        _storage = LocalStorage(get_settings().upload_dir)
    return _storage


def set_storage(s: Storage | None) -> None:
    global _storage
    _storage = s
