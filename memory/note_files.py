"""Shared file operations for explicit edits and automatic consolidation."""
import asyncio
import os
import tempfile
from pathlib import Path
from weakref import WeakValueDictionary

_locks = WeakValueDictionary()


def memory_lock(path: Path) -> asyncio.Lock:
    return _locks.setdefault(path.absolute(), asyncio.Lock())


async def finish_write(coro):
    """Keep the caller's lock until the file operation has actually stopped."""
    task = asyncio.create_task(coro)
    try:
        return await asyncio.shield(task)
    except asyncio.CancelledError:
        await task
        raise


def _atomic_write(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = tempfile.NamedTemporaryFile(mode="w", encoding="utf-8", dir=path.parent, delete=False)
    temp = Path(tmp.name)
    try:
        with tmp as f:
            f.write(text)
            f.flush()
            os.fsync(f.fileno())
        os.replace(temp, path)
    finally:
        temp.unlink(missing_ok=True)
