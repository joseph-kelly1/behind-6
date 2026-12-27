"""CSV export, club backup and restore routes."""

from __future__ import annotations

from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import Response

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
