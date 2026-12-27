"""Club analysis switches and role checks."""

from __future__ import annotations

LOCAL_POLICY = {
    "ballDetection": True,
    "rallySuggestions": True,
    "playerUpload": True,
    "playerExport": True,
}

DEFAULT_CLUB_POLICY = {
    "ballDetection": True,
    "rallySuggestions": True,
    "playerUpload": False,
    "playerExport": False,
}

LOGGED_OUT_POLICY = {
    "ballDetection": False,
    "rallySuggestions": False,
    "playerUpload": False,
    "playerExport": False,
}

POLICY_KEYS = ("ballDetection", "rallySuggestions", "playerUpload", "playerExport")


def copy_policy(policy: dict) -> dict:
    return {key: bool(policy[key]) for key in POLICY_KEYS}


def merge_policy(current: dict, incoming: dict) -> dict:
    if not isinstance(incoming, dict):
        raise ValueError("Policy body must be an object")
    merged = copy_policy(current)
    known = False
    for key in POLICY_KEYS:
        if key not in incoming:
            continue
        known = True
        value = incoming[key]
        if not isinstance(value, bool):
            raise ValueError(f"{key} must be true or false")
        merged[key] = value
    if not known:
        raise ValueError("Policy body needs at least one switch")
    extra = set(incoming) - set(POLICY_KEYS)
    if extra:
        raise ValueError("Unknown policy field")
    return merged


def can_edit(role: str | None, local: bool = False) -> bool:
    if local:
        return True
    return role in {"admin", "coach"}


def can_admin(role: str | None, local: bool = False) -> bool:
    if local:
        return True
    return role == "admin"


def can_review(role: str | None, local: bool = False) -> bool:
    if local:
        return True
    return role in {"admin", "coach"}


def can_upload(role: str | None, policy: dict, local: bool = False) -> bool:
    if local:
        return True
    if role in {"admin", "coach"}:
        return True
    return role == "player" and bool(policy.get("playerUpload"))


def can_export(role: str | None, policy: dict, local: bool = False) -> bool:
    if local:
        return True
    if role in {"admin", "coach"}:
        return True
    return role == "player" and bool(policy.get("playerExport"))


def allow_suggestions(policy: dict, has_file: bool, local: bool = False) -> bool:
    if local:
        return True
    if not policy.get("rallySuggestions"):
        return False
    if has_file:
        return True
    return bool(policy.get("ballDetection"))
