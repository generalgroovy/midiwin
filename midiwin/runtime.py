"""Single runtime per profile directory. PIDs are informational, never kill targets."""
from __future__ import annotations

import errno
import json
import msvcrt
import os
import time
import uuid
from contextlib import contextmanager
from pathlib import Path
from typing import Callable, Iterator


@contextmanager
def _lock(path: Path) -> Iterator[bool]:
    # Windows releases the byte-range lock even on a crash. Keep this file
    # separate from the metadata, so status queries can still read the latter.
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.with_suffix(".lock").open("a+b") as stream:
        stream.seek(0)
        try:
            msvcrt.locking(stream.fileno(), msvcrt.LK_NBLCK, 1)
        except OSError as exc:
            if exc.errno not in (errno.EACCES, errno.EDEADLK):
                raise
            yield False
        else:
            yield True


def _read(path: Path) -> str:
    try:
        return path.read_text(encoding="ascii").strip()
    except FileNotFoundError:
        return ""


def _check_legacy(marker: str) -> None:
    """Older installations wrote a bare PID and cannot accept a safe stop request."""
    if not marker.isdecimal() or not 0 < int(marker) <= 0xFFFFFFFF:
        return
    import psutil
    try:
        args = psutil.Process(int(marker)).cmdline()
    except psutil.NoSuchProcess:
        return
    except psutil.Error as error:
        raise RuntimeError("Cannot verify the previous MIDIWIN runtime.") from error
    if args[1:3] == ["-m", "midiwin"] or any(
        Path(arg).name.lower() == "midiwin.exe" for arg in args[:2]
    ):
        raise RuntimeError("Close the previous MIDIWIN runtime from its original installation first.")


def stop_marker(path: Path, session: str) -> Path:
    return path.with_suffix(f".{uuid.UUID(hex=session).hex}.stop")


def request_stop(path: Path, session: str) -> None:
    """A console can request shutdown even while its Python launcher is starting."""
    path.parent.mkdir(parents=True, exist_ok=True)
    stop_marker(path, session).touch()


@contextmanager
def claim_runtime(path: Path, mode: str, config: Path | None, *,
                  session: str | None = None) -> Iterator[Callable[[], bool]]:
    with _lock(path) as acquired:
        if not acquired:
            raise RuntimeError("MIDIWIN is already running. Check --runtime-status first.")
        _check_legacy(_read(path))
        session = uuid.UUID(hex=session).hex if session else uuid.uuid4().hex
        stop = stop_marker(path, session)
        info = {"pid": os.getpid(), "mode": mode, "session": session,
                "config": str(config.resolve()) if config is not None else None}
        path.write_text(json.dumps(info), encoding="ascii")
        try:
            yield stop.is_file
        finally:
            path.unlink(missing_ok=True)
            stop.unlink(missing_ok=True)


def runtime_info(path: Path) -> dict | None:
    with _lock(path) as acquired:
        marker = _read(path)
        if acquired:
            _check_legacy(marker)
            return None  # Any metadata left after a crash is stale.
    try:
        info = json.loads(marker)
        if (isinstance(info, dict) and type(info.get("pid")) is int and info["pid"] > 0
                and info.get("mode") in ("active", "monitor", "dry-run")
                and (info["config"] is None or Path(info["config"]).is_absolute())
                and uuid.UUID(hex=info["session"]).hex == info["session"]):
            return info
    except (ValueError, KeyError, TypeError, AttributeError):
        pass
    raise RuntimeError("MIDIWIN is busy but runtime details are unavailable. Retry shortly.")


def stop_runtime(path: Path, expected_pid: int | None) -> int | None:
    info = runtime_info(path)
    if info is None:
        return None
    if expected_pid is not None and (info["pid"] != expected_pid or info["mode"] != "active"):
        raise RuntimeError("The active runtime changed. Check --runtime-status and retry.")
    # Only the observed session will honor this request, even if a different
    # worker starts between the status check and the write.
    request_stop(path, info["session"])
    deadline = time.monotonic() + 4
    while time.monotonic() < deadline:
        with _lock(path) as acquired:
            if acquired:
                return info["pid"]
        time.sleep(0.05)
    raise TimeoutError("Stop request timed out. Check --runtime-status before retrying.")
