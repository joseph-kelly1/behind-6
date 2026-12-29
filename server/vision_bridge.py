"""Call vision.media and keep one encoded sample per process or data directory."""

from __future__ import annotations

import json
import os
import shutil
import tempfile
import threading
from pathlib import Path

import av

from server.sample_id import SAMPLE_GENERATION, is_current_synthetic_sample, is_old_synthetic_sample

_CACHE_LOCK = threading.Lock()
_PROCESS_SAMPLE = tempfile.TemporaryDirectory(prefix="behind6-sample-")

# scripts/check.sh encodes the sample once, then each test process copies it.
_SEED = os.environ.get("BEHIND6_SAMPLE_SEED")
if _SEED:
    shutil.copytree(_SEED, _PROCESS_SAMPLE.name, dirs_exist_ok=True)


def process_sample_dir() -> Path:
    """Private sample directory for this process. Tests reuse it across stores."""
    return Path(_PROCESS_SAMPLE.name)


def _vision():
    from vision import media

    return media


def make_sample(path: Path) -> None:
    _vision().make_sample(Path(path))


def prepare(source: Path, playback: Path) -> dict:
    return _vision().prepare(Path(source), Path(playback))


def calibrate(corners: list, point: list) -> dict:
    return _vision().calibrate(corners, point)


def suggest(source: Path, times: list[float], duration: float, proposal: Path | None = None, progress=None):
    proposal_path = None if proposal is None else Path(proposal)
    return _vision().suggest(Path(source), times, duration, proposal_path, progress)


def render(source: Path, output: Path, intervals: list[dict], before: float, after: float, progress=None) -> dict:
    return _vision().render(Path(source), Path(output), intervals, before, after, progress)


def probe_timing(path: Path) -> dict:
    """Read presentation times from an already encoded clip without re-encoding."""
    path = Path(path)
    times: list[float] = []
    last_duration = None
    with av.open(str(path)) as container:
        if not container.streams.video:
            raise ValueError(f"no video stream in {path}")
        stream = container.streams.video[0]
        origin = 0.0
        if stream.start_time is not None:
            origin = float(stream.start_time * stream.time_base)
        for frame in container.decode(video=0):
            if frame.pts is None:
                times.append(0.0)
            else:
                times.append(float(frame.pts * frame.time_base) - origin)
            duration_ticks = getattr(frame, "duration", None) or 0
            if duration_ticks:
                last_duration = float(duration_ticks * frame.time_base)
        if not times:
            raise ValueError(f"no readable frames in {path}")
        if len(times) >= 2 and times[-1] > times[0]:
            fps = (len(times) - 1) / (times[-1] - times[0])
        else:
            rate = stream.average_rate or stream.base_rate or stream.guessed_rate
            fps = float(rate) if rate else 30.0
        if last_duration is None:
            last_duration = 1.0 / fps if fps > 0 else 0.0
        duration = times[-1] + last_duration
        if container.duration:
            container_duration = float(container.duration) / 1_000_000
            if container_duration > duration:
                duration = container_duration
    return {"duration": float(duration), "fps": float(fps), "times": times}


def _write_sample(directory: Path) -> dict:
    directory.mkdir(parents=True, exist_ok=True)
    source = directory / "source.mp4"
    playback = directory / "playback.mp4"
    meta = directory / "info.json"
    next_source = directory / "source.next.mp4"
    next_playback = directory / "playback.next.mp4"
    make_sample(next_source)
    shutil.copy2(next_source, next_playback)
    info = probe_timing(next_source)
    info["generation"] = SAMPLE_GENERATION
    next_source.replace(source)
    next_playback.replace(playback)
    meta.write_text(json.dumps(info))
    return {"source": source, "playback": playback, "info": info}


def _cache_is_current(directory: Path, source: Path, playback: Path, meta: Path) -> bool:
    if not (source.is_file() and playback.is_file() and meta.is_file()):
        return False
    try:
        info = json.loads(meta.read_text())
    except Exception:
        return False
    if info.get("generation") == SAMPLE_GENERATION and is_current_synthetic_sample(source):
        return True
    if is_old_synthetic_sample(source):
        return False
    if is_current_synthetic_sample(source):
        info["generation"] = SAMPLE_GENERATION
        meta.write_text(json.dumps(info))
        return True
    return False


def cached_sample(cache_dir: Path | None = None) -> dict:
    """Build the synthetic clip once in cache_dir, or in this process temp dir."""
    directory = Path(cache_dir) if cache_dir is not None else process_sample_dir()
    with _CACHE_LOCK:
        source = directory / "source.mp4"
        playback = directory / "playback.mp4"
        meta = directory / "info.json"
        if _cache_is_current(directory, source, playback, meta):
            info = json.loads(meta.read_text())
            return {"source": source, "playback": playback, "info": info}
        if source.is_file() and not is_old_synthetic_sample(source) and not is_current_synthetic_sample(source):
            if source.is_file() and playback.is_file() and meta.is_file():
                info = json.loads(meta.read_text())
                return {"source": source, "playback": playback, "info": info}
        return _write_sample(directory)


def copy_cached_sample(source: Path, playback: Path, cache_dir: Path | None = None) -> dict:
    cached = cached_sample(cache_dir)
    Path(source).parent.mkdir(parents=True, exist_ok=True)
    shutil.copy2(cached["source"], source)
    shutil.copy2(cached["playback"], playback)
    return cached["info"]
