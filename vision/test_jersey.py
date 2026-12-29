from __future__ import annotations

import cv2
import numpy as np

from vision.jersey import read_jersey


def _jersey(text: str, *, background: tuple[int, int, int], foreground: tuple[int, int, int],
            face: int = cv2.FONT_HERSHEY_SIMPLEX, scale: float = 1.7, noise: int = 0) -> np.ndarray:
    image = np.full((150, 100, 3), background, dtype=np.uint8)
    if text:
        (width, _), _ = cv2.getTextSize(text, face, scale, 3)
        cv2.putText(image, text, ((100 - width) // 2, 80), face, scale, foreground, 3, cv2.LINE_AA)
    if noise:
        rng = np.random.default_rng(31)
        image = np.clip(image.astype(np.int16) + rng.normal(0, noise, image.shape), 0, 255).astype(np.uint8)
    return image


def test_reads_high_contrast_single_and_double_digits():
    specimens = [
        (_jersey("7", background=(40, 40, 180), foreground=(255, 255, 255), noise=3), "7"),
        (_jersey("12", background=(30, 130, 30), foreground=(245, 245, 245),
                 face=cv2.FONT_HERSHEY_DUPLEX, scale=1.6), "12"),
        (_jersey("21", background=(230, 230, 230), foreground=(25, 25, 25),
                 face=cv2.FONT_HERSHEY_COMPLEX), "21"),
    ]
    for image, expected in specimens:
        reading = read_jersey(image)
        assert reading["jersey"] == expected
        assert reading["reason"] == "template_match"
        assert 0 <= reading["confidence"] <= 1


def test_blank_jersey_and_tiny_crop_abstain():
    blank = _jersey("", background=(80, 100, 160), foreground=(220, 220, 220))
    assert read_jersey(blank)["jersey"] is None
    assert read_jersey(np.zeros((12, 10, 3), dtype=np.uint8))["reason"] == "crop_too_small"
