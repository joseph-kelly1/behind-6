"""Call vision.media and keep one encoded sample per process or data directory."""

from __future__ import annotations

import json
import shutil
import tempfile
import threading
from pathlib import Path

import av

_CACHE_LOCK = threading.Lock()
_PROCESS_SAMPLE = tempfile.TemporaryDirectory(prefix="behind6-sample-")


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


def suggest(source: Path, times: list[float], duration: float, proposal: Path | None = None):
    proposal_path = None if proposal is None else Path(proposal)
    return _vision().suggest(Path(source), times, duration, proposal_path)


def render(source: Path, output: Path, intervals: list[dict], before: float, after: float) -> dict:
    return _vision().render(Path(source), Path(output), intervals, before, after)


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


def cached_sample(cache_dir: Path | None = None) -> dict:
    """Build the synthetic clip once in cache_dir, or in this process temp dir."""
    directory = Path(cache_dir) if cache_dir is not None else process_sample_dir()
    with _CACHE_LOCK:
        source = directory / "source.mp4"
        playback = directory / "playback.mp4"
        meta = directory / "info.json"
        if source.is_file() and playback.is_file() and meta.is_file():
            info = json.loads(meta.read_text())
            return {"source": source, "playback": playback, "info": info}
        directory.mkdir(parents=True, exist_ok=True)
        make_sample(source)
        shutil.copy2(source, playback)
        info = probe_timing(source)
        meta.write_text(json.dumps(info))
        return {"source": source, "playback": playback, "info": info}


def copy_cached_sample(source: Path, playback: Path, cache_dir: Path | None = None) -> dict:
    cached = cached_sample(cache_dir)
    Path(source).parent.mkdir(parents=True, exist_ok=True)
    shutil.copy2(cached["source"], source)
    shutil.copy2(cached["playback"], playback)
    return cached["info"]
