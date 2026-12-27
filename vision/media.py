"""Prepare match film, suggest rallies, render reels and map court pixels."""

from __future__ import annotations

import sys
from pathlib import Path

import cv2
import numpy as np

_STARTER = Path(__file__).resolve().parent.parent / "starter"
if str(_STARTER) not in sys.path:
    sys.path.insert(0, str(_STARTER))

from vball import court  # noqa: E402


def calibrate(corners, point):
    """Map an image pixel to app metres from four court corners.

    corners are pixels in near-left, near-right, far-right, far-left order.
    App axes: near left (0, 0), far right (9, 18), net at y = 9.
    """
    image = np.float32(corners)
    if image.shape != (4, 2):
        raise ValueError("corners must be four [x, y] pixel pairs")
    # court.py uses x along the 18 m length and y along the 9 m width.
    model = np.float32([[0.0, 0.0], [0.0, 9.0], [18.0, 9.0], [18.0, 0.0]])
    homography = cv2.getPerspectiveTransform(model, image)
    mapped = court.to_court(homography, [point])[0]
    return {"x": float(mapped[1]), "y": float(mapped[0])}
