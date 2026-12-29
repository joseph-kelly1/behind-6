"""Fetch and open the local models for finding people and reading jersey numbers.

Run `python -m vision.models` once to download them. The app never downloads them by itself.
"""

from __future__ import annotations

import hashlib
import os
import re
import urllib.request
from pathlib import Path

import onnxruntime as ort

_TEXT = "https://huggingface.co/PaddlePaddle/PP-OCRv6_tiny_rec_onnx/resolve/2612ab37152ae0a677521bae4e1e3d4fb4cf7c30/"
MODELS = {
    "person": ("yolox_s.onnx", "https://github.com/Megvii-BaseDetection/YOLOX/releases/download/0.1.1rc0/yolox_s.onnx",
               "c5c2d13e59ae883e6af3b45daea64af4833a4951c92d116ec270d9ddbe998063"),
    "text": ("jersey_text.onnx", _TEXT + "inference.onnx", "9ef676d6ed3c88256a2d92c640c44f25b0c40947e111b14b8be8f594091563e6"),
    "characters": ("jersey_text.yml", _TEXT + "inference.yml", "66170210bad538e83fff3c4a3867e547d6bf20b50d64b20347c4b913f3034ea1"),
}
VERSION = "yolox_s-ppocrv6_tiny-1"
MISSING = "The player models are not installed. Run `python -m vision.models` in the app folder, then try again."


class ModelsMissing(RuntimeError):
    def __init__(self):
        super().__init__(MISSING)


def folder() -> Path:
    return Path(os.environ.get("BEHIND6_MODELS") or Path(__file__).resolve().parents[1] / "models")


def installed() -> bool:
    return all((folder() / name).is_file() for name, _, _ in MODELS.values())


def fetch() -> None:
    folder().mkdir(parents=True, exist_ok=True)
    for name, url, digest in MODELS.values():
        target = folder() / name
        if target.is_file() and hashlib.sha256(target.read_bytes()).hexdigest() == digest:
            print(f"{name} is already installed")
            continue
        request = urllib.request.Request(url, headers={"User-Agent": "model-download"})
        with urllib.request.urlopen(request, timeout=60) as response:
            data = response.read()
        if hashlib.sha256(data).hexdigest() != digest:
            raise SystemExit(f"{name} did not match its checksum. Nothing was installed for it.")
        part = target.with_suffix(".part")
        part.write_bytes(data)
        part.replace(target)
        print(f"{name} installed, {len(data) / 1e6:.0f} MB")


def session(kind: str, threads: int) -> ort.InferenceSession:
    if not installed():
        raise ModelsMissing()
    options = ort.SessionOptions()
    options.intra_op_num_threads = threads
    options.log_severity_level = 3
    return ort.InferenceSession(str(folder() / MODELS[kind][0]), options, providers=["CPUExecutionProvider"])


def text_characters() -> list[str]:
    """The reader's characters in output order. Index 0 is the blank and the last is a space."""
    lines = (folder() / MODELS["characters"][0]).read_text(encoding="utf-8").splitlines()
    found = []
    for line in lines[lines.index("  character_dict:") + 1:]:
        match = re.match(r"\s*- (.*)$", line)
        if not match:
            break
        value = match.group(1)
        if len(value) > 1 and value[0] == value[-1] and value[0] in "'\"":
            value = value[1:-1]
        found.append(value)
    return ["", *found, " "]


if __name__ == "__main__":
    fetch()
