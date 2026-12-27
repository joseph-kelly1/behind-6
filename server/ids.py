"""Opaque media identifiers that cannot escape the data directory."""

from __future__ import annotations

import re
import secrets

SAFE_ID = re.compile(r"^[A-Za-z0-9_-]{1,64}$")


def new_id(prefix: str) -> str:
    return f"{prefix}_{secrets.token_hex(8)}"


def is_safe_id(value: str) -> bool:
    return bool(value) and SAFE_ID.fullmatch(value) is not None
