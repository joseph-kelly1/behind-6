"""Password hashing, opaque sessions and the club membership database."""

from __future__ import annotations

import hashlib
import hmac
import json
import secrets
import sqlite3
import threading
from datetime import datetime, timedelta, timezone
from pathlib import Path

from server.ids import new_id

COOKIE_NAME = "behind6_session"
SESSION_DAYS = 14
SCRYPT_N = 2**14
SCRYPT_R = 8
SCRYPT_P = 1
SCRYPT_DKLEN = 32
ROLES = {"admin", "coach", "player"}
MIN_PASSWORD = 8


def utc_now() -> datetime:
    return datetime.now(timezone.utc).replace(microsecond=0)


def iso_now() -> str:
    return utc_now().isoformat().replace("+00:00", "Z")


def hash_password(password: str) -> str:
    if not isinstance(password, str) or len(password) < MIN_PASSWORD:
        raise ValueError("Password must be at least 8 characters")
    salt = secrets.token_bytes(16)
    digest = hashlib.scrypt(
        password.encode("utf-8"),
        salt=salt,
        n=SCRYPT_N,
        r=SCRYPT_R,
        p=SCRYPT_P,
        dklen=SCRYPT_DKLEN,
    )
    return f"scrypt${SCRYPT_N}${SCRYPT_R}${SCRYPT_P}${salt.hex()}${digest.hex()}"


def verify_password(password: str, stored: str) -> bool:
    if not isinstance(password, str) or not isinstance(stored, str):
        return False
    try:
        kind, n_text, r_text, p_text, salt_hex, digest_hex = stored.split("$")
        if kind != "scrypt":
            return False
        expected = bytes.fromhex(digest_hex)
        digest = hashlib.scrypt(
            password.encode("utf-8"),
            salt=bytes.fromhex(salt_hex),
            n=int(n_text),
            r=int(r_text),
            p=int(p_text),
            dklen=len(expected),
        )
    except (ValueError, TypeError):
        return False
    return hmac.compare_digest(digest, expected)


def hash_token(token: str) -> str:
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


def new_session_token() -> str:
    return secrets.token_urlsafe(32)


class AuthStore:
    def __init__(self, db_path: Path):
        self.db_path = Path(db_path)
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self._lock = threading.Lock()
        self._init_db()

    def connect(self) -> sqlite3.Connection:
        conn = sqlite3.connect(self.db_path, timeout=30)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA foreign_keys = ON")
        return conn

    def _init_db(self) -> None:
        with self.connect() as conn:
            conn.execute(
                "CREATE TABLE IF NOT EXISTS meta (key TEXT PRIMARY KEY, value TEXT NOT NULL)"
            )
            conn.execute(
                """CREATE TABLE IF NOT EXISTS clubs (
                    id TEXT PRIMARY KEY,
                    name TEXT NOT NULL,
                    owner_id TEXT NOT NULL,
                    created_at TEXT NOT NULL
                )"""
            )
            conn.execute(
                """CREATE TABLE IF NOT EXISTS members (
                    id TEXT PRIMARY KEY,
                    club_id TEXT NOT NULL,
                    name TEXT NOT NULL,
                    password_hash TEXT NOT NULL,
                    role TEXT NOT NULL,
                    revoked INTEGER NOT NULL DEFAULT 0,
                    created_at TEXT NOT NULL,
                    UNIQUE (club_id, name)
                )"""
            )
            conn.execute(
                """CREATE TABLE IF NOT EXISTS sessions (
                    token_hash TEXT PRIMARY KEY,
                    member_id TEXT NOT NULL,
                    club_id TEXT NOT NULL,
                    created_at TEXT NOT NULL,
                    expires_at TEXT NOT NULL
                )"""
            )
            conn.execute(
                """CREATE TABLE IF NOT EXISTS policy (
                    club_id TEXT PRIMARY KEY,
                    ball_detection INTEGER NOT NULL,
                    rally_suggestions INTEGER NOT NULL,
                    player_upload INTEGER NOT NULL,
                    player_export INTEGER NOT NULL
                )"""
            )
            conn.execute(
                """CREATE TABLE IF NOT EXISTS playlists (
                    id TEXT PRIMARY KEY,
                    club_id TEXT NOT NULL,
                    member_id TEXT NOT NULL,
                    name TEXT NOT NULL,
                    video_id TEXT NOT NULL,
                    intervals TEXT NOT NULL,
                    before_pad REAL NOT NULL,
                    after_pad REAL NOT NULL,
                    created_at TEXT NOT NULL
                )"""
            )
            conn.execute(
                """CREATE TABLE IF NOT EXISTS corrections (
                    id TEXT PRIMARY KEY,
                    club_id TEXT NOT NULL,
                    member_id TEXT NOT NULL,
                    rally_id TEXT NOT NULL,
                    note TEXT NOT NULL,
                    patch TEXT,
                    status TEXT NOT NULL,
                    created_at TEXT NOT NULL
                )"""
            )
            row = conn.execute("SELECT value FROM meta WHERE key = 'mode'").fetchone()
            if row is None:
                conn.execute("INSERT INTO meta (key, value) VALUES ('mode', 'local')")

    def mode(self) -> str:
        with self.connect() as conn:
            row = conn.execute("SELECT value FROM meta WHERE key = 'mode'").fetchone()
        if row is None:
            return "local"
        return row["value"] if row["value"] in {"local", "club"} else "local"

    def set_mode(self, mode: str) -> None:
        if mode not in {"local", "club"}:
            raise ValueError("Unknown mode")
        with self._lock:
            with self.connect() as conn:
                conn.execute(
                    "INSERT OR REPLACE INTO meta (key, value) VALUES ('mode', ?)",
                    (mode,),
                )

    def list_clubs(self) -> list[dict]:
        with self.connect() as conn:
            rows = conn.execute("SELECT id, name FROM clubs ORDER BY name, id").fetchall()
        return [{"id": row["id"], "name": row["name"]} for row in rows]

    def get_club(self, club_id: str) -> dict | None:
        with self.connect() as conn:
            row = conn.execute("SELECT * FROM clubs WHERE id = ?", (club_id,)).fetchone()
        if row is None:
            return None
        return {
            "id": row["id"],
            "name": row["name"],
            "ownerId": row["owner_id"],
            "createdAt": row["created_at"],
        }

    def create_club(self, club_name: str, owner_name: str, password: str) -> tuple[dict, dict]:
        club_name = _clean_name(club_name, "Club name")
        owner_name = _clean_name(owner_name, "Name")
        password_hash = hash_password(password)
        club_id = new_id("club")
        member_id = new_id("mem")
        created = iso_now()
        with self._lock:
            with self.connect() as conn:
                conn.execute(
                    "INSERT INTO clubs (id, name, owner_id, created_at) VALUES (?, ?, ?, ?)",
                    (club_id, club_name, member_id, created),
                )
                conn.execute(
                    """INSERT INTO members
                       (id, club_id, name, password_hash, role, revoked, created_at)
                       VALUES (?, ?, ?, ?, 'admin', 0, ?)""",
                    (member_id, club_id, owner_name, password_hash, created),
                )
                conn.execute(
                    """INSERT INTO policy
                       (club_id, ball_detection, rally_suggestions, player_upload, player_export)
                       VALUES (?, 1, 1, 0, 0)""",
                    (club_id,),
                )
        club = self.get_club(club_id)
        member = self.get_member(member_id)
        assert club is not None and member is not None
        return club, member

    def get_member(self, member_id: str) -> dict | None:
        with self.connect() as conn:
            row = conn.execute("SELECT * FROM members WHERE id = ?", (member_id,)).fetchone()
        return None if row is None else _member_from_row(row)

    def find_member(self, club_id: str, name: str) -> dict | None:
        with self.connect() as conn:
            row = conn.execute(
                "SELECT * FROM members WHERE club_id = ? AND name = ?",
                (club_id, name),
            ).fetchone()
        return None if row is None else _member_from_row(row)

    def list_members(self, club_id: str) -> list[dict]:
        club = self.get_club(club_id)
        owner_id = None if club is None else club["ownerId"]
        with self.connect() as conn:
            rows = conn.execute(
                "SELECT * FROM members WHERE club_id = ? ORDER BY name, id",
                (club_id,),
            ).fetchall()
        members = []
        for row in rows:
            item = _public_member(row)
            item["owner"] = row["id"] == owner_id
            members.append(item)
        return members

    def add_member(self, club_id: str, name: str, password: str, role: str) -> dict:
        if self.get_club(club_id) is None:
            raise ValueError("Unknown club")
        name = _clean_name(name, "Name")
        role = _clean_role(role)
        password_hash = hash_password(password)
        member_id = new_id("mem")
        created = iso_now()
        try:
            with self._lock:
                with self.connect() as conn:
                    conn.execute(
                        """INSERT INTO members
                           (id, club_id, name, password_hash, role, revoked, created_at)
                           VALUES (?, ?, ?, ?, ?, 0, ?)""",
                        (member_id, club_id, name, password_hash, role, created),
                    )
        except sqlite3.IntegrityError as exc:
            raise ValueError("That name is already used in this club") from exc
        member = self.get_member(member_id)
        assert member is not None
        return member

    def update_member(self, club_id: str, member_id: str, changes: dict) -> dict:
        club = self.get_club(club_id)
        member = self.get_member(member_id)
        if club is None or member is None or member["clubId"] != club_id:
            raise KeyError("Unknown member")
        name = member["name"]
        role = member["role"]
        revoked = member["revoked"]
        password_hash = None
        if "name" in changes and changes["name"] is not None:
            name = _clean_name(changes["name"], "Name")
        if "role" in changes and changes["role"] is not None:
            role = _clean_role(changes["role"])
        if "revoked" in changes and changes["revoked"] is not None:
            if not isinstance(changes["revoked"], bool):
                raise ValueError("revoked must be true or false")
            revoked = changes["revoked"]
        if "password" in changes and changes["password"] is not None:
            password_hash = hash_password(changes["password"])
        if member_id == club["ownerId"]:
            if revoked:
                raise ValueError("Transfer ownership before revoking the owner")
            if role != "admin":
                raise ValueError("The owner must stay an admin")
        try:
            with self._lock:
                with self.connect() as conn:
                    if password_hash is None:
                        conn.execute(
                            "UPDATE members SET name = ?, role = ?, revoked = ? WHERE id = ?",
                            (name, role, 1 if revoked else 0, member_id),
                        )
                    else:
                        conn.execute(
                            """UPDATE members
                               SET name = ?, role = ?, revoked = ?, password_hash = ?
                               WHERE id = ?""",
                            (name, role, 1 if revoked else 0, password_hash, member_id),
                        )
                    if revoked:
                        conn.execute("DELETE FROM sessions WHERE member_id = ?", (member_id,))
        except sqlite3.IntegrityError as exc:
            raise ValueError("That name is already used in this club") from exc
        updated = self.get_member(member_id)
        assert updated is not None
        return updated

    def transfer_owner(self, club_id: str, member_id: str) -> dict:
        club = self.get_club(club_id)
        member = self.get_member(member_id)
        if club is None or member is None or member["clubId"] != club_id:
            raise KeyError("Unknown member")
        if member["revoked"]:
            raise ValueError("Cannot transfer ownership to a revoked member")
        with self._lock:
            with self.connect() as conn:
                conn.execute(
                    "UPDATE members SET role = 'admin' WHERE id = ?",
                    (member_id,),
                )
                conn.execute(
                    "UPDATE clubs SET owner_id = ? WHERE id = ?",
                    (member_id, club_id),
                )
        updated = self.get_club(club_id)
        assert updated is not None
        return updated

    def authenticate(self, club_id: str, name: str, password: str) -> dict | None:
        member = self.find_member(club_id, name.strip() if isinstance(name, str) else "")
        if member is None or member["revoked"]:
            return None
        if not verify_password(password, member["passwordHash"]):
            return None
        return member

    def create_session(self, member_id: str, club_id: str) -> str:
        token = new_session_token()
        created = utc_now()
        expires = created + timedelta(days=SESSION_DAYS)
        with self._lock:
            with self.connect() as conn:
                conn.execute(
                    """INSERT INTO sessions (token_hash, member_id, club_id, created_at, expires_at)
                       VALUES (?, ?, ?, ?, ?)""",
                    (
                        hash_token(token),
                        member_id,
                        club_id,
                        created.isoformat().replace("+00:00", "Z"),
                        expires.isoformat().replace("+00:00", "Z"),
                    ),
                )
        return token

    def resolve_session(self, token: str | None) -> dict | None:
        if not token:
            return None
        now = iso_now()
        with self.connect() as conn:
            row = conn.execute(
                """SELECT sessions.member_id, sessions.club_id, sessions.expires_at,
                          members.name, members.role, members.revoked, members.club_id AS member_club
                   FROM sessions
                   JOIN members ON members.id = sessions.member_id
                   WHERE sessions.token_hash = ?""",
                (hash_token(token),),
            ).fetchone()
        if row is None:
            return None
        if row["expires_at"] <= now:
            self.delete_session(token)
            return None
        if row["revoked"] or row["member_club"] != row["club_id"]:
            return None
        club = self.get_club(row["club_id"])
        if club is None:
            return None
        return {
            "memberId": row["member_id"],
            "clubId": row["club_id"],
            "name": row["name"],
            "role": row["role"],
            "owner": club["ownerId"] == row["member_id"],
            "clubName": club["name"],
        }

    def delete_session(self, token: str | None) -> None:
        if not token:
            return
        with self._lock:
            with self.connect() as conn:
                conn.execute("DELETE FROM sessions WHERE token_hash = ?", (hash_token(token),))

    def get_policy_row(self, club_id: str) -> dict | None:
        with self.connect() as conn:
            row = conn.execute("SELECT * FROM policy WHERE club_id = ?", (club_id,)).fetchone()
        if row is None:
            return None
        return {
            "ballDetection": bool(row["ball_detection"]),
            "rallySuggestions": bool(row["rally_suggestions"]),
            "playerUpload": bool(row["player_upload"]),
            "playerExport": bool(row["player_export"]),
        }

    def save_policy(self, club_id: str, policy: dict) -> dict:
        with self._lock:
            with self.connect() as conn:
                conn.execute(
                    """INSERT OR REPLACE INTO policy
                       (club_id, ball_detection, rally_suggestions, player_upload, player_export)
                       VALUES (?, ?, ?, ?, ?)""",
                    (
                        club_id,
                        1 if policy["ballDetection"] else 0,
                        1 if policy["rallySuggestions"] else 0,
                        1 if policy["playerUpload"] else 0,
                        1 if policy["playerExport"] else 0,
                    ),
                )
        saved = self.get_policy_row(club_id)
        assert saved is not None
        return saved

    def list_playlists(self, club_id: str, member_id: str) -> list[dict]:
        with self.connect() as conn:
            rows = conn.execute(
                """SELECT * FROM playlists
                   WHERE club_id = ? AND member_id = ?
                   ORDER BY created_at DESC, id""",
                (club_id, member_id),
            ).fetchall()
        return [_playlist_from_row(row) for row in rows]

    def get_playlist(self, club_id: str, member_id: str, playlist_id: str) -> dict | None:
        with self.connect() as conn:
            row = conn.execute(
                "SELECT * FROM playlists WHERE id = ? AND club_id = ? AND member_id = ?",
                (playlist_id, club_id, member_id),
            ).fetchone()
        return None if row is None else _playlist_from_row(row)

    def add_playlist(self, club_id: str, member_id: str, body: dict) -> dict:
        playlist_id = new_id("plist")
        created = iso_now()
        with self._lock:
            with self.connect() as conn:
                conn.execute(
                    """INSERT INTO playlists
                       (id, club_id, member_id, name, video_id, intervals, before_pad, after_pad, created_at)
                       VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                    (
                        playlist_id,
                        club_id,
                        member_id,
                        body["name"],
                        body["videoId"],
                        json.dumps(body["intervals"]),
                        float(body["before"]),
                        float(body["after"]),
                        created,
                    ),
                )
        saved = self.get_playlist(club_id, member_id, playlist_id)
        assert saved is not None
        return saved

    def delete_playlist(self, club_id: str, member_id: str, playlist_id: str) -> bool:
        with self._lock:
            with self.connect() as conn:
                cursor = conn.execute(
                    "DELETE FROM playlists WHERE id = ? AND club_id = ? AND member_id = ?",
                    (playlist_id, club_id, member_id),
                )
                return cursor.rowcount > 0

    def add_correction(self, club_id: str, member_id: str, rally_id: str, note: str, patch) -> dict:
        correction_id = new_id("corr")
        created = iso_now()
        with self._lock:
            with self.connect() as conn:
                conn.execute(
                    """INSERT INTO corrections
                       (id, club_id, member_id, rally_id, note, patch, status, created_at)
                       VALUES (?, ?, ?, ?, ?, ?, 'open', ?)""",
                    (
                        correction_id,
                        club_id,
                        member_id,
                        rally_id,
                        note,
                        None if patch is None else json.dumps(patch),
                        created,
                    ),
                )
        saved = self.get_correction(club_id, correction_id)
        assert saved is not None
        return saved

    def get_correction(self, club_id: str, correction_id: str) -> dict | None:
        with self.connect() as conn:
            row = conn.execute(
                """SELECT corrections.*, members.name AS author_name
                   FROM corrections
                   JOIN members ON members.id = corrections.member_id
                   WHERE corrections.id = ? AND corrections.club_id = ?""",
                (correction_id, club_id),
            ).fetchone()
        return None if row is None else _correction_from_row(row)

    def list_corrections(self, club_id: str, member_id: str | None = None) -> list[dict]:
        with self.connect() as conn:
            if member_id is None:
                rows = conn.execute(
                    """SELECT corrections.*, members.name AS author_name
                       FROM corrections
                       JOIN members ON members.id = corrections.member_id
                       WHERE corrections.club_id = ?
                       ORDER BY corrections.created_at DESC, corrections.id""",
                    (club_id,),
                ).fetchall()
            else:
                rows = conn.execute(
                    """SELECT corrections.*, members.name AS author_name
                       FROM corrections
                       JOIN members ON members.id = corrections.member_id
                       WHERE corrections.club_id = ? AND corrections.member_id = ?
                       ORDER BY corrections.created_at DESC, corrections.id""",
                    (club_id, member_id),
                ).fetchall()
        return [_correction_from_row(row) for row in rows]

    def set_correction_status(self, club_id: str, correction_id: str, status: str) -> dict:
        if status not in {"accepted", "rejected"}:
            raise ValueError("status must be accepted or rejected")
        with self._lock:
            with self.connect() as conn:
                cursor = conn.execute(
                    "UPDATE corrections SET status = ? WHERE id = ? AND club_id = ?",
                    (status, correction_id, club_id),
                )
                if cursor.rowcount == 0:
                    raise KeyError("Unknown correction")
        saved = self.get_correction(club_id, correction_id)
        assert saved is not None
        return saved


def public_member(member: dict, owner_id: str | None = None) -> dict:
    return {
        "id": member["id"],
        "name": member["name"],
        "role": member["role"],
        "owner": member["id"] == owner_id if owner_id is not None else False,
        "revoked": bool(member["revoked"]),
    }


def _member_from_row(row: sqlite3.Row) -> dict:
    return {
        "id": row["id"],
        "clubId": row["club_id"],
        "name": row["name"],
        "passwordHash": row["password_hash"],
        "role": row["role"],
        "revoked": bool(row["revoked"]),
        "createdAt": row["created_at"],
    }


def _public_member(row: sqlite3.Row) -> dict:
    return {
        "id": row["id"],
        "name": row["name"],
        "role": row["role"],
        "revoked": bool(row["revoked"]),
    }


def _playlist_from_row(row: sqlite3.Row) -> dict:
    return {
        "id": row["id"],
        "name": row["name"],
        "videoId": row["video_id"],
        "intervals": json.loads(row["intervals"]),
        "before": row["before_pad"],
        "after": row["after_pad"],
        "createdAt": row["created_at"],
    }


def _correction_from_row(row: sqlite3.Row) -> dict:
    patch = row["patch"]
    return {
        "id": row["id"],
        "rallyId": row["rally_id"],
        "note": row["note"],
        "patch": None if patch is None else json.loads(patch),
        "status": row["status"],
        "authorId": row["member_id"],
        "authorName": row["author_name"],
        "createdAt": row["created_at"],
    }


def _clean_name(value: str, label: str) -> str:
    if not isinstance(value, str) or not value.strip():
        raise ValueError(f"{label} is required")
    cleaned = value.strip()
    if len(cleaned) > 80:
        raise ValueError(f"{label} is too long")
    return cleaned


def _clean_role(role: str) -> str:
    if role not in ROLES:
        raise ValueError("role must be admin, coach or player")
    return role
