"""CSV export, club backup and restore routes."""

from __future__ import annotations

import tempfile
from pathlib import Path

from fastapi import FastAPI, File, Form, HTTPException, Request, UploadFile
from fastapi.responses import JSONResponse, Response, StreamingResponse
from starlette.background import BackgroundTask
from starlette.concurrency import run_in_threadpool

from server.store import CHUNK, ConflictError
from server.transfer_archive import ArchiveError, write_backup_zip
from server.transfer_csv import build_export_csv
from server.transfer_restore import restore_backup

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

    @app.post("/api/restore")
    async def restore(
        request: Request,
        file: UploadFile = File(...),
        revision: int = Form(...),
    ):
        require_access(request, "admin")
        store = resolve_store(request)
        handle = tempfile.NamedTemporaryFile(prefix="behind6-restore-", suffix=".zip", delete=False)
        zip_path = Path(handle.name)
        try:
            wrote = 0
            while True:
                chunk = await file.read(CHUNK)
                if not chunk:
                    break
                handle.write(chunk)
                wrote += len(chunk)
            handle.close()
            if wrote == 0:
                raise HTTPException(status_code=400, detail="Backup file is empty")
            try:
                return await run_in_threadpool(restore_backup, store, zip_path, revision)
            except ConflictError as exc:
                return JSONResponse(
                    status_code=409,
                    content={"detail": "stale revision", "revision": exc.revision},
                )
            except ArchiveError as exc:
                raise HTTPException(status_code=400, detail=str(exc)) from exc
        finally:
            try:
                handle.close()
            except Exception:
                pass
            zip_path.unlink(missing_ok=True)
