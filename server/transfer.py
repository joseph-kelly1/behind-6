"""CSV export, club backup and restore routes."""

from __future__ import annotations

import tempfile
from pathlib import Path

from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import Response, StreamingResponse
from starlette.background import BackgroundTask

from server.transfer_archive import write_backup_zip
from server.transfer_csv import build_export_csv

SIDES = {"home", "away"}


def register_transfer_routes(app: FastAPI, resolve_store, require_access) -> None:
    @app.get("/api/export.csv")
    def export_csv(
        request: Request,
        setId: str | None = None,
        rotationTeam: str = "home",
        rotation: int | None = None,
    ):
        require_access(request, "export")
        store = resolve_store(request)
        if rotationTeam not in SIDES:
            raise HTTPException(status_code=400, detail="rotationTeam must be home or away")
        if rotation is not None and rotation not in (1, 2, 3, 4, 5, 6):
            raise HTTPException(status_code=400, detail="rotation must be 1 through 6")
        project = store.get_project()
        if setId is not None:
            known = {item.get("id") for item in project.get("sets") or []}
            if setId not in known:
                raise HTTPException(status_code=404, detail="Unknown set")
        body = build_export_csv(
            project,
            set_id=setId,
            rotation_team=rotationTeam,
            rotation=rotation,
        )
        return Response(
            content=body,
            media_type="text/csv; charset=utf-8",
            headers={"Content-Disposition": 'attachment; filename="export.csv"'},
        )

    @app.get("/api/backup")
    def backup(request: Request, includeMedia: bool = False):
        require_access(request, "admin")
        store = resolve_store(request)
        handle = tempfile.NamedTemporaryFile(prefix="behind6-backup-", suffix=".zip", delete=False)
        handle.close()
        zip_path = Path(handle.name)
        try:
            write_backup_zip(zip_path, store, include_media=includeMedia)
        except Exception:
            zip_path.unlink(missing_ok=True)
            raise

        def stream():
            with zip_path.open("rb") as body:
                while True:
                    chunk = body.read(64 * 1024)
                    if not chunk:
                        break
                    yield chunk

        return StreamingResponse(
            stream(),
            media_type="application/zip",
            headers={"Content-Disposition": 'attachment; filename="behind6-backup.zip"'},
            background=BackgroundTask(lambda: zip_path.unlink(missing_ok=True)),
        )
