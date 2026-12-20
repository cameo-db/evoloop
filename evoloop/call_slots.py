"""Run-local locking for model calls made by separate controller and CLI processes.

Hold the common lock only while issuing a number or recording a result. A
numbered file stays locked through the model call. If a process exits, its
OS lock disappears, so a later caller can reclaim the unrecorded slot.
"""
from __future__ import annotations

import os
from contextlib import contextmanager
from pathlib import Path
from typing import BinaryIO, Iterator, List

if os.name == "nt":
    import msvcrt
else:
    import fcntl


def _lock(handle: BinaryIO, wait: bool = True) -> bool:
    if os.name == "nt":
        handle.seek(0)
        try:
            msvcrt.locking(handle.fileno(), msvcrt.LK_LOCK if wait else msvcrt.LK_NBLCK, 1)
        except PermissionError:
            if wait:
                raise
            return False
    else:
        try:
            fcntl.flock(handle, fcntl.LOCK_EX | (0 if wait else fcntl.LOCK_NB))
        except BlockingIOError:
            if wait:
                raise
            return False
    return True


@contextmanager
def locked(run_dir: str) -> Iterator[Path]:
    folder = Path(run_dir) / ".call-slots"
    folder.mkdir(exist_ok=True)
    with (folder / "lock").open("a+b") as guard:
        _lock(guard)
        yield folder


def active(folder: Path) -> List[int]:
    """Check for abandoned reservations while holding the common lock."""
    held = []
    for path in folder.iterdir():
        if not path.name.isdecimal():
            continue
        with path.open("r+b") as handle:
            if not _lock(handle, wait=False):
                held.append(int(path.name))
                continue
        path.unlink()
    return held


def reserve(folder: Path, number: int) -> BinaryIO:
    handle = (folder / str(number)).open("x+b")
    try:
        _lock(handle)
    except OSError:
        handle.close()
        raise
    return handle


def release(handle: BinaryIO) -> None:
    handle.close()
    os.unlink(handle.name)
