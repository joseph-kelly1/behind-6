"""HTTP API and static UI for the local Behind 6 demo."""

from __future__ import annotations

import os
from pathlib import Path

from fastapi import FastAPI, File, Form, HTTPException, Request, UploadFile
from fastapi.responses import FileResponse, JSONResponse, Response, StreamingResponse
from fastapi.staticfiles import StaticFiles
from starlette.concurrency import run_in_threadpool

from scoring.rotations import walk_set
from scoring.stats import team_points_conceded, verified_stats
from server.ids import is_safe_id
from server.store import CHUNK, ConflictError, Store
from server import vision_bridge

SIDES = {"home", "away"}

ROOT = Path(__file__).resolve().parent.parent
WEB_DIST = ROOT / "web" / "dist"


def data_dir() -> Path:
    return Path(os.environ.get("BEHIND6_DATA", ROOT / "data"))


def create_app(store: Store | None = None) -> FastAPI:
    app = FastAPI(title="Behind 6")
    app.state.store = store or Store(data_dir())

    def current() -> Store:
        return app.state.store

    @app.get("/api/project")
    def get_project():
        return current().get_project()

    @app.put("/api/project")
    async def put_project(request: Request):
        try:
            body = await request.json()
        except Exception as exc:
            raise HTTPException(status_code=400, detail="Project body must be JSON") from exc
        try:
            return current().put_project(body)
        except ConflictError as exc:
            return JSONResponse(
                status_code=409,
                content={"detail": "stale revision", "revision": exc.revision},
            )
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

    @app.get("/api/history")
    def get_history():
        return {"revisions": current().list_history()}

    @app.get("/api/history/{revision}")
    def get_history_revision(revision: int):
        snapshot = current().get_history(revision)
        if snapshot is None:
            raise HTTPException(status_code=404, detail="Unknown revision")
        return snapshot

    @app.get("/api/report")
    def get_report(setId: str):
        project = current().get_project()
        set_obj = next((item for item in project.get("sets") or [] if item.get("id") == setId), None)
        if set_obj is None:
            raise HTTPException(status_code=404, detail="Unknown set")
        walked = walk_set(set_obj, project)
        conceded = team_points_conceded(set_obj)
        return {
            "rows": walked["rows"],
            "homeScore": walked["homeScore"],
            "awayScore": walked["awayScore"],
            "homePointsConceded": conceded["home"],
            "awayPointsConceded": conceded["away"],
            "stats": verified_stats(project, set_id=setId),
        }

    @app.get("/api/match-report")
    def get_match_report(
        setId: str | None = None,
        rotationTeam: str = "home",
        rotation: int | None = None,
    ):
        if rotationTeam not in SIDES:
            raise HTTPException(status_code=400, detail="rotationTeam must be home or away")
        if rotation is not None and rotation not in (1, 2, 3, 4, 5, 6):
            raise HTTPException(status_code=400, detail="rotation must be 1 through 6")
        project = current().get_project()
        sets = list(project.get("sets") or [])
        if setId is not None:
            sets = [item for item in sets if item.get("id") == setId]
            if not sets:
                raise HTTPException(status_code=404, detail="Unknown set")
        report_sets = []
        for set_obj in sets:
            walked = walk_set(set_obj, project)
            report_sets.append(
                {
                    "id": set_obj.get("id"),
                    "homeScore": walked["homeScore"],
                    "awayScore": walked["awayScore"],
                    "rows": walked["rows"],
                    "conflicts": walked.get("conflicts") or [],
                    "complete": bool(set_obj.get("complete")),
                }
            )
        return {
            "sets": report_sets,
            "stats": _match_stats(project, setId, rotationTeam, rotation),
        }

    @app.post("/api/video")
    async def post_video(file: UploadFile = File(...)):
        store = current()
        video_id, source, playback = store.prepare_import_paths(file.filename or "upload.mp4")
        wrote = 0
        with source.open("wb") as handle:
            while True:
                chunk = await file.read(CHUNK)
                if not chunk:
                    break
                handle.write(chunk)
                wrote += len(chunk)
        if wrote == 0:
            raise HTTPException(status_code=400, detail="Video file is empty")
        try:
            return await run_in_threadpool(store.finish_import, video_id, source, playback)
        except Exception as exc:
            raise HTTPException(status_code=400, detail=f"Could not read video: {exc}") from exc

    @app.get("/api/video/{video_id}/timing")
    def get_video_timing(video_id: str):
        if not is_safe_id(video_id):
            raise HTTPException(status_code=400, detail="Invalid video id")
        media = current().get_media(video_id)
        if media is None:
            raise HTTPException(status_code=404, detail="Unknown video")
        return {"times": media["times"], "duration": media["duration"], "fps": media["fps"]}

    @app.get("/api/video/{video_id}")
    def get_video(video_id: str, request: Request):
        if not is_safe_id(video_id):
            raise HTTPException(status_code=400, detail="Invalid video id")
        path = current().playback_path(video_id)
        if path is None or not path.is_file():
            raise HTTPException(status_code=404, detail="Unknown video")
        return range_file(path, request, "video/mp4")

    @app.post("/api/suggestions")
    async def post_suggestions(
        videoId: str = Form(...),
        file: UploadFile | None = File(None),
    ):
        if not is_safe_id(videoId):
            raise HTTPException(status_code=400, detail="Invalid video id")
        store = current()
        media = store.get_media(videoId)
        source = store.source_path(videoId)
        if media is None or source is None or not source.is_file():
            raise HTTPException(status_code=404, detail="Unknown video")
        proposal = None
        if file is not None and file.filename:
            try:
                proposal = store.proposal_path(file.filename)
            except ValueError as exc:
                raise HTTPException(status_code=400, detail=str(exc)) from exc
            with proposal.open("wb") as handle:
                while True:
                    chunk = await file.read(CHUNK)
                    if not chunk:
                        break
                    handle.write(chunk)
        try:
            intervals = await run_in_threadpool(
                vision_bridge.suggest, source, media["times"], media["duration"], proposal
            )
        except Exception as exc:
            raise HTTPException(status_code=400, detail=f"Could not suggest rallies: {exc}") from exc
        cleaned = []
        for item in intervals or []:
            cleaned.append({"start": float(item["start"]), "end": float(item["end"])})
        return {"intervals": cleaned}

    @app.post("/api/reel")
    async def post_reel(request: Request):
        try:
            body = await request.json()
        except Exception as exc:
            raise HTTPException(status_code=400, detail="Reel body must be JSON") from exc
        video_id = body.get("videoId")
        if not isinstance(video_id, str) or not is_safe_id(video_id):
            raise HTTPException(status_code=400, detail="Invalid video id")
        intervals = body.get("intervals") or []
        before = float(body.get("before") or 0)
        after = float(body.get("after") or 0)
        try:
            saved = await run_in_threadpool(current().save_reel, video_id, intervals, before, after)
        except FileNotFoundError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc
        except Exception as exc:
            raise HTTPException(status_code=400, detail=f"Could not render reel: {exc}") from exc
        return {"url": saved["url"], "manifestUrl": saved["manifestUrl"]}

    @app.get("/api/reel/{reel_id}")
    def get_reel(reel_id: str):
        if not is_safe_id(reel_id):
            raise HTTPException(status_code=400, detail="Invalid reel id")
        path = current().reel_file(reel_id, manifest=False)
        if path is None or not path.is_file():
            raise HTTPException(status_code=404, detail="Unknown reel")
        return FileResponse(path, media_type="video/mp4", filename="reel.mp4")

    @app.get("/api/reel/{reel_id}/manifest")
    def get_reel_manifest(reel_id: str):
        if not is_safe_id(reel_id):
            raise HTTPException(status_code=400, detail="Invalid reel id")
        path = current().reel_file(reel_id, manifest=True)
        if path is None or not path.is_file():
            raise HTTPException(status_code=404, detail="Unknown reel")
        return FileResponse(path, media_type="application/json", filename="manifest.json")

    @app.post("/api/calibrate")
    async def post_calibrate(request: Request):
        try:
            body = await request.json()
        except Exception as exc:
            raise HTTPException(status_code=400, detail="Calibration body must be JSON") from exc
        corners = body.get("corners")
        point = body.get("point")
        if not isinstance(corners, list) or len(corners) != 4 or not isinstance(point, list):
            raise HTTPException(status_code=400, detail="Need four corners and one point")
        try:
            mapped = vision_bridge.calibrate(corners, point)
        except Exception as exc:
            raise HTTPException(status_code=400, detail=f"Could not calibrate: {exc}") from exc
        return {"x": float(mapped["x"]), "y": float(mapped["y"])}

    if WEB_DIST.is_dir():
        app.mount("/", StaticFiles(directory=WEB_DIST, html=True), name="ui")
    else:

        @app.get("/")
        def root():
            return {
                "name": "Behind 6",
                "api": "/api/project",
                "ui": "Build the web app into web/dist to serve the film review pages.",
            }

    return app


def _match_stats(project: dict, set_id: str | None, rotation_team: str, rotation: int | None):
    try:
        from scoring.match_stats import match_stats
    except ImportError:
        return None
    return match_stats(
        project,
        set_id=set_id,
        rotation_team=rotation_team,
        rotation=rotation,
    )


def range_file(path: Path, request: Request, media_type: str):
    size = path.stat().st_size
    range_header = request.headers.get("range")
    if not range_header:
        return FileResponse(path, media_type=media_type, headers={"Accept-Ranges": "bytes"})
    units, _, spec = range_header.partition("=")
    if units.strip() != "bytes" or "-" not in spec:
        raise HTTPException(status_code=416, detail="Invalid range")
    start_text, _, end_text = spec.partition("-")
    try:
        start = int(start_text) if start_text else 0
        end = int(end_text) if end_text else size - 1
    except ValueError as exc:
        raise HTTPException(status_code=416, detail="Invalid range") from exc
    if start_text == "" and end_text:
        length = int(end_text)
        start = max(size - length, 0)
        end = size - 1
    end = min(end, size - 1)
    if start > end or start >= size:
        return Response(status_code=416, headers={"Content-Range": f"bytes */{size}"})

    def stream():
        with path.open("rb") as handle:
            handle.seek(start)
            remaining = end - start + 1
            while remaining > 0:
                chunk = handle.read(min(64 * 1024, remaining))
                if not chunk:
                    break
                remaining -= len(chunk)
                yield chunk

    headers = {
        "Content-Range": f"bytes {start}-{end}/{size}",
        "Accept-Ranges": "bytes",
        "Content-Length": str(end - start + 1),
    }
    return StreamingResponse(stream(), status_code=206, media_type=media_type, headers=headers)


_app = None


def __getattr__(name: str):
    global _app
    if name == "app":
        if _app is None:
            _app = create_app()
        return _app
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")
