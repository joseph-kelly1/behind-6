"""Small offline baseline for high contrast jersey numbers in cropped images."""

from __future__ import annotations

import argparse
import json
from pathlib import Path

import cv2
import numpy as np


_GLYPH_SIZE = (24, 36)
_FONT_FACES = (cv2.FONT_HERSHEY_SIMPLEX, cv2.FONT_HERSHEY_DUPLEX, cv2.FONT_HERSHEY_COMPLEX)


def _templates() -> dict[str, list[np.ndarray]]:
    result: dict[str, list[np.ndarray]] = {}
    for digit in "0123456789":
        result[digit] = []
        for face in _FONT_FACES:
            for scale in (0.8, 1.0, 1.2):
              for thickness in (1, 2, 3, 4):
                canvas = np.zeros((_GLYPH_SIZE[1], _GLYPH_SIZE[0]), dtype=np.uint8)
                (width, height), baseline = cv2.getTextSize(digit, face, scale, thickness)
                x = max(0, (_GLYPH_SIZE[0] - width) // 2)
                y = max(height, (_GLYPH_SIZE[1] + height - baseline) // 2)
                cv2.putText(canvas, digit, (x, y), face, scale, 255, thickness, cv2.LINE_AA)
                result[digit].append((canvas > 80).astype(np.uint8))
    return result


_DIGIT_TEMPLATES = _templates()


def _thresholds(image: np.ndarray) -> list[np.ndarray]:
    gray = cv2.cvtColor(image, cv2.COLOR_BGR2GRAY) if image.ndim == 3 else image
    gray = cv2.GaussianBlur(gray, (3, 3), 0)
    _, bright = cv2.threshold(gray, 0, 255, cv2.THRESH_BINARY + cv2.THRESH_OTSU)
    adaptive = cv2.adaptiveThreshold(gray, 255, cv2.ADAPTIVE_THRESH_GAUSSIAN_C,
                                     cv2.THRESH_BINARY, 15, 4)
    return [bright, cv2.bitwise_not(bright), adaptive, cv2.bitwise_not(adaptive)]


def _glyph_score(glyph: np.ndarray) -> tuple[str, float, float]:
    normalized = cv2.resize(glyph, _GLYPH_SIZE, interpolation=cv2.INTER_NEAREST)
    normalized = (normalized > 0).astype(np.uint8)
    ranked = []
    for digit, templates in _DIGIT_TEMPLATES.items():
        score = max(float(np.mean(normalized == template)) for template in templates)
        ranked.append((score, digit))
    ranked.sort(reverse=True)
    return ranked[0][1], ranked[0][0], ranked[0][0] - ranked[1][0]


def read_jersey(crop: np.ndarray) -> dict:
    """Read one or two contrasting digits from a cropped upper torso image.

    Confidence is a ranking score, not a calibrated probability. Ambiguous or
    low quality crops return a null jersey so the caller can abstain.
    """
    if crop is None or crop.size == 0 or crop.shape[0] < 24 or crop.shape[1] < 16:
        return {"jersey": None, "confidence": 0.0, "reason": "crop_too_small"}
    height, width = crop.shape[:2]
    # Full player crops benefit from an upper torso window. Tight jersey crops
    # remain usable because this window keeps the central area.
    torso = crop[int(height * 0.05):max(int(height * 0.72), 1),
                 int(width * 0.12):max(int(width * 0.88), 1)]
    candidates = []
    for threshold_index, binary in enumerate(_thresholds(torso)):
        count, _, stats, _ = cv2.connectedComponentsWithStats(binary, 8)
        components = []
        for label in range(1, count):
            x, y, w, h, area = (int(v) for v in stats[label])
            if h < torso.shape[0] * 0.23 or w < torso.shape[1] * 0.045 or area < 12:
                continue
            if h > torso.shape[0] * 0.92 or w > torso.shape[1] * 0.7:
                continue
            components.append((x, y, w, h, area, binary[y:y + h, x:x + w]))
        components.sort(key=lambda item: item[0])
        # One or two vertically aligned components are accepted. Ignore larger
        # groups because they often come from wrinkles or background clutter.
        for start in range(len(components)):
            for size in (1, 2):
                group = components[start:start + size]
                if len(group) != size:
                    continue
                if size == 2:
                    a, b = group
                    if abs((a[1] + a[3] / 2) - (b[1] + b[3] / 2)) > max(a[3], b[3]) * 0.3:
                        continue
                    if b[0] - (a[0] + a[2]) > torso.shape[1] * 0.18:
                        continue
                digits = [_glyph_score(item[5]) for item in group]
                mean_score = sum(item[1] for item in digits) / size
                margin = min(item[2] for item in digits)
                quality = mean_score + margin * 0.7 + (0.20 if size == 2 else 0.0)
                candidates.append((quality, mean_score, margin, "".join(item[0] for item in digits), size,
                                   threshold_index))
    if not candidates:
        return {"jersey": None, "confidence": 0.0, "reason": "no_digit_candidates"}
    # Require support from separate threshold passes. One threshold can turn a
    # wrinkle or logo into a convincing looking glyph, so isolated matches abstain.
    ranked = []
    for candidate in candidates:
        quality, score, margin, jersey, size, _ = candidate
        support = {item[5] for item in candidates if item[3] == jersey and item[4] == size}
        ranked.append((quality + min(len(support), 3) * 0.025, score, margin, jersey, size, len(support)))
    ranked.sort(reverse=True)
    _, score, margin, jersey, size, support = ranked[0]
    # Keep thresholds conservative: synthetic or poor crops should abstain.
    confidence = max(0.0, min(1.0, (score - 0.55) / 0.40))
    if support < 2 or score < (0.52 if size == 2 else 0.60) or margin < 0.03 or confidence < 0.12:
        return {"jersey": None, "confidence": confidence, "reason": "ambiguous_digit"}
    return {"jersey": jersey, "confidence": confidence, "reason": "template_match"}


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("crop", type=Path, help="cropped jersey or player image")
    args = parser.parse_args(argv)
    image = cv2.imread(str(args.crop))
    if image is None:
        parser.error(f"could not read image: {args.crop}")
    print(json.dumps(read_jersey(image)))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
