"""Check an uploaded film before the app stores and transcodes it."""

from __future__ import annotations

import errno
import shutil
from pathlib import Path

import av
from fastapi import HTTPException, UploadFile
from starlette.concurrency import run_in_threadpool

from server.store import CHUNK

# Free space that must remain after an import or a reel.
RESERVE_BYTES = 256 * 1024 * 1024
# The playback copy is H.264. It can be larger than a phone's HEVC original.
PLAYBACK_PER_ORIGINAL = 1.5
# H.264 at the quality the app uses, in bits per pixel per frame.
PLAYBACK_BITS_PER_PIXEL = 0.1
PREVIEW_FRAMES = 5
UNSUPPORTED = "This film could not be decoded. Convert it to MP4 (H.264) and import it again."
FULL = "The disk filled up during the import. Free some space and import the film again."


def require_space(folder: Path, needed: int) -> None:
    """Refuse with 507 when the disk cannot hold the new files and a reserve."""
    free = shutil.disk_usage(folder).free
    required = int(needed) + RESERVE_BYTES
    if free < required:
        raise HTTPException(
            status_code=507,
            detail=(
                f"Not enough free disk space. This needs about {_size(required)} "
                f"and {_size(free)} is free."
            ),
        )


def _size(count: int) -> str:
    if count >= 1024**3:
        return f"{count / 1024**3:.1f} GB"
    return f"{max(1, round(count / 1024**2))} MB"


def check_film(source: Path) -> int:
    """Decode the first frames and return an estimate of the playback copy in bytes."""
    with av.open(str(source)) as container:
        if not container.streams.video:
            raise ValueError("no video stream")
        stream = container.streams.video[0]
        decoded = 0
        for frame in container.decode(stream):
            decoded += 1
            if decoded >= PREVIEW_FRAMES:
                break
        if not decoded:
            raise ValueError("no readable frames")
        duration = container.duration / 1_000_000 if container.duration else 0.0
        rate = float(stream.average_rate or 30)
        pixels = stream.codec_context.width * stream.codec_context.height
        return int(duration * rate * pixels * PLAYBACK_BITS_PER_PIXEL / 8)


async def receive_film(store, file: UploadFile) -> dict:
    """Store one upload and prepare its playback copy, or leave nothing behind."""
    size = file.size or 0
    require_space(store.media_dir, size + int(size * PLAYBACK_PER_ORIGINAL))
    video_id, source, playback = store.prepare_import_paths(file.filename or "upload.mp4")
    done = False
    try:
        wrote = 0
        with source.open("wb") as handle:
            while chunk := await file.read(CHUNK):
                handle.write(chunk)
                wrote += len(chunk)
        if wrote == 0:
            raise HTTPException(status_code=400, detail="Video file is empty")
        try:
            estimate = await run_in_threadpool(check_film, source)
        except Exception as exc:
            raise HTTPException(status_code=400, detail=f"Could not read video: {UNSUPPORTED}") from exc
        require_space(store.media_dir, estimate)
        try:
            result = await run_in_threadpool(store.finish_import, video_id, source, playback)
        except Exception as exc:
            if getattr(exc, "errno", None) == errno.ENOSPC:
                raise
            raise HTTPException(status_code=400, detail=f"Could not read video: {exc}") from exc
        from server.footage import record_import

        record_import(store, video_id, file.filename)
        done = True
        return result
    except OSError as exc:
        if exc.errno == errno.ENOSPC:
            raise HTTPException(status_code=507, detail=FULL) from exc
        raise
    finally:
        if not done:
            _discard(source, playback)


def _discard(source: Path, playback: Path) -> None:
    """Remove only the files this import created. The folder stays if anything else is in it."""
    source.unlink(missing_ok=True)
    playback.unlink(missing_ok=True)
    try:
        source.parent.rmdir()
    except OSError:
        pass
