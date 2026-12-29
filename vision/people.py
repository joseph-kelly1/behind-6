"""Find people in film frames and read their jersey numbers with local models."""

from __future__ import annotations

import re

import cv2
import numpy as np

from vision.models import session, text_characters

PERSON_SCORE = 0.35
NUMBER_SCORE = 0.6
# Parts of a person box that can hold a number: top, height, left, right.
_WINDOWS = [(top, height, left, right)
            for top, height in ((.17, .12), (.2, .13), (.2, .17), (.24, .13), (.16, .2))
            for left, right in ((.15, .85), (.3, .8), (.2, .7))]


class People:
    def __init__(self, threads: int = 4):
        self._finder = session("person", threads)
        self._reader = session("text", threads)
        self._characters = text_characters()
        shape = self._finder.get_inputs()[0].shape
        self._size = (int(shape[2]), int(shape[3]))
        grid, stride = [], []
        for step in (8, 16, 32):
            rows, columns = np.mgrid[:self._size[0] // step, :self._size[1] // step]
            grid.append(np.stack([columns.ravel(), rows.ravel()], 1))
            stride.append(np.full((columns.size, 1), step))
        self._grid, self._stride = np.concatenate(grid), np.concatenate(stride)

    def find(self, image: np.ndarray) -> list[dict]:
        """Boxes as [x1, y1, x2, y2] in film pixels, with a score."""
        height, width = self._size
        ratio = min(height / image.shape[0], width / image.shape[1])
        small = cv2.resize(image, (int(image.shape[1] * ratio), int(image.shape[0] * ratio)))
        padded = np.full((height, width, 3), 114, np.uint8)
        padded[:small.shape[0], :small.shape[1]] = small
        tensor = padded.transpose(2, 0, 1)[None].astype(np.float32)
        out = self._finder.run(None, {self._finder.get_inputs()[0].name: tensor})[0][0]
        score = out[:, 4] * out[:, 5]  # objectness by the person class
        keep = score > PERSON_SCORE
        centre = (out[keep, :2] + self._grid[keep]) * self._stride[keep]
        size = np.exp(out[keep, 2:4]) * self._stride[keep]
        corner = (centre - size / 2) / ratio
        size, score = size / ratio, score[keep]
        kept = cv2.dnn.NMSBoxes(np.concatenate([corner, size], 1).tolist(), score.tolist(), PERSON_SCORE, 0.6)
        return [
            {"box": [float(corner[i][0]), float(corner[i][1]), float(corner[i][0] + size[i][0]), float(corner[i][1] + size[i][1])],
             "score": float(score[i])}
            for i in np.array(kept, dtype=int).ravel()
        ]

    def read_number(self, image: np.ndarray, box: list[float]) -> dict[str, float]:
        """Votes for each number of one or two digits seen on the upper body, each from 0 to 1."""
        x1, y1, x2, y2 = box
        tall, wide = y2 - y1, x2 - x1
        crops = []
        for top, height, left, right in _WINDOWS:
            crop = image[max(0, int(y1 + top * tall)):max(0, int(y1 + (top + height) * tall)),
                         max(0, int(x1 + left * wide)):max(0, int(x1 + right * wide))]
            if crop.size and min(crop.shape[:2]) >= 8:
                crops.append(crop)
        if not crops:
            return {}
        votes: dict[str, float] = {}
        for text, score in self._read(crops):
            if score >= NUMBER_SCORE and re.fullmatch(r"[0-9]{1,2}", text):
                votes[text] = votes.get(text, 0.0) + score / len(_WINDOWS)
        return votes

    def _read(self, crops: list[np.ndarray]) -> list[tuple[str, float]]:
        batch = np.zeros((len(crops), 3, 48, 160), np.float32)
        for index, crop in enumerate(crops):
            width = min(160, max(16, int(48 * crop.shape[1] / crop.shape[0])))
            batch[index, :, :, :width] = (cv2.resize(crop, (width, 48)).astype(np.float32) / 127.5 - 1).transpose(2, 0, 1)
        result = []
        for steps in self._reader.run(None, {self._reader.get_inputs()[0].name: batch})[0]:
            best, score = steps.argmax(1), steps.max(1)
            text, scores = "", []
            for at, index in enumerate(best):
                if index and (at == 0 or best[at - 1] != index):
                    text += self._characters[index]
                    scores.append(float(score[at]))
            result.append((text.strip(), min(scores) if scores else 0.0))
        return result
