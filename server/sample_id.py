"""Identify the old synthetic sample that merged all ten rallies."""

from __future__ import annotations

from pathlib import Path

import av
import numpy as np

SAMPLE_GENERATION = "2"
OLD_WIDTH = 960
OLD_HEIGHT = 540


def _known_sample_frame(path: Path):
    """Read one frame only when container metadata matches the sample bounds."""
    with av.open(str(path)) as container:
        if not container.streams.video:
            return None, 0, 0, 0
        stream = container.streams.video[0]
        width = int(stream.codec_context.width or 0)
        height = int(stream.codec_context.height or 0)
        frames = int(stream.frames or 0)
        if width != OLD_WIDTH or height != OLD_HEIGHT or not 1700 <= frames <= 1900:
            return None, width, height, frames
        frame = next(container.decode(video=0), None)
        if frame is None:
            return None, width, height, frames
        return frame.to_ndarray(format="bgr24"), width, height, frames


def _matches_old_sample(frame) -> bool:
    if frame is None:
        return False
    clock = frame[58:88, 40:200]
    bar = frame[26:38, 50:200]
    white = int(np.count_nonzero(np.all(clock >= 220, axis=2)))
    dark = int(np.count_nonzero(np.all(bar <= 40, axis=2)))
    return white >= 80 and dark >= 200


def is_old_synthetic_sample(path: Path) -> bool:
    """True only for the pre-f1f1d1a sample with the bright clock and progress bar."""
    path = Path(path)
    if not path.is_file():
        return False
    try:
        frame, width, height, frames = _known_sample_frame(path)
    except Exception:
        return False
    return _matches_old_sample(frame)


def is_current_synthetic_sample(path: Path) -> bool:
    """True for the current 60 second synthetic clip with the muted bottom clock."""
    path = Path(path)
    if not path.is_file():
        return False
    try:
        frame, width, height, frames = _known_sample_frame(path)
    except Exception:
        return False
    if frame is None or width != OLD_WIDTH or height != OLD_HEIGHT:
        return False
    if frames < 1700 or frames > 1900:
        return False
    if _matches_old_sample(frame):
        return False
    clock = frame[510:536, 16:160]
    field = frame[8:20, 8:20]
    return float(clock.std()) > 8.0 and float(field.mean()) > 30.0
