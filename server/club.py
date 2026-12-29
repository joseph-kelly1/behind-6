"""Club mode registry and isolated per club project stores."""

from __future__ import annotations

import shutil
import threading
from contextlib import nullcontext
from pathlib import Path

from server.auth import AuthStore
from server.store import Store

PROJECT_NAMES = ("app.sqlite", "app.sqlite-wal", "app.sqlite-shm", "media", "reels", "uploads")


class ClubHub:
    def __init__(self, data_dir: Path, local_store: Store, sample_dir: Path | None = None):
        self.data_dir = Path(data_dir)
        self.data_dir.mkdir(parents=True, exist_ok=True)
        self.local_store = local_store
        self.sample_dir = Path(sample_dir) if sample_dir is not None else Path(local_store.sample_dir)
        self.auth = AuthStore(self.data_dir / "club.sqlite")
        self.clubs_dir = self.data_dir / "clubs"
        self.clubs_dir.mkdir(exist_ok=True)
        self._stores: dict[str, Store] = {}
        self._lock = threading.Lock()
        # The job worker replaces this, so that no job writes while setup moves the data.
        self.pause_jobs = nullcontext

    def mode(self) -> str:
        return self.auth.mode()

    def club_dir(self, club_id: str) -> Path:
        return self.clubs_dir / club_id

    def store_for_club(self, club_id: str) -> Store:
        if self.auth.get_club(club_id) is None:
            raise KeyError("Unknown club")
        with self._lock:
            store = self._stores.get(club_id)
            if store is None:
                store = Store(self.club_dir(club_id), sample_dir=self.sample_dir)
                self._stores[club_id] = store
            return store

    def setup_first_club(self, club_name: str, name: str, password: str) -> tuple[dict, dict]:
        with self.pause_jobs():
            return self._setup_first_club(club_name, name, password)

    def _setup_first_club(self, club_name: str, name: str, password: str) -> tuple[dict, dict]:
        if self.auth.mode() != "local":
            raise RuntimeError("Club mode is already enabled")
        if self.auth.list_clubs():
            raise RuntimeError("Club mode is already enabled")
        club, owner = self.auth.create_club(club_name, name, password)
        try:
            self._adopt_local_project(club["id"])
            self.store_for_club(club["id"])
            self.auth.set_mode("club")
        except Exception:
            self._rollback_setup(club["id"])
            raise
        return club, owner

    def create_isolated_club(self, club_name: str, name: str, password: str) -> tuple[dict, dict]:
        if self.auth.mode() != "club":
            raise RuntimeError("Club mode is not enabled")
        club, owner = self.auth.create_club(club_name, name, password)
        self.store_for_club(club["id"])
        return club, owner

    def _adopt_local_project(self, club_id: str) -> None:
        dest = self.club_dir(club_id)
        dest.mkdir(parents=True, exist_ok=True)
        moved: list[str] = []
        try:
            for name in PROJECT_NAMES:
                src = self.data_dir / name
                if not src.exists():
                    continue
                target = dest / name
                if target.exists():
                    raise RuntimeError(f"Club store already has {name}")
                shutil.move(str(src), str(target))
                moved.append(name)
        except Exception:
            for name in reversed(moved):
                current = dest / name
                if current.exists():
                    shutil.move(str(current), str(self.data_dir / name))
            raise

    def _rollback_setup(self, club_id: str) -> None:
        dest = self.club_dir(club_id)
        if dest.exists():
            for name in PROJECT_NAMES:
                current = dest / name
                target = self.data_dir / name
                if current.exists() and not target.exists():
                    shutil.move(str(current), str(target))
            shutil.rmtree(dest, ignore_errors=True)
        with self.auth._lock:
            with self.auth.connect() as conn:
                conn.execute("DELETE FROM sessions WHERE club_id = ?", (club_id,))
                conn.execute("DELETE FROM playlists WHERE club_id = ?", (club_id,))
                conn.execute("DELETE FROM corrections WHERE club_id = ?", (club_id,))
                conn.execute("DELETE FROM policy WHERE club_id = ?", (club_id,))
                conn.execute("DELETE FROM members WHERE club_id = ?", (club_id,))
                conn.execute("DELETE FROM clubs WHERE id = ?", (club_id,))
                conn.execute("INSERT OR REPLACE INTO meta (key, value) VALUES ('mode', 'local')")
        self._stores.pop(club_id, None)
