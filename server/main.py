"""HTTP API and static UI for the local Behind 6 demo."""

from __future__ import annotations

import os
import sqlite3
from pathlib import Path
from urllib.parse import urlparse

from fastapi import FastAPI, File, Form, HTTPException, Request, UploadFile
from fastapi.responses import FileResponse, JSONResponse, Response, StreamingResponse
from fastapi.staticfiles import StaticFiles
from starlette.concurrency import run_in_threadpool

from scoring.rotations import walk_set
from scoring.rules import rule_warnings
from scoring.stats import team_points_conceded, verified_stats
from server.auth import COOKIE_NAME, SESSION_DAYS, public_member
from server.club import ClubHub
from server.ids import is_safe_id
from server.policy import (
    DEFAULT_CLUB_POLICY,
    LOCAL_POLICY,
    LOGGED_OUT_POLICY,
    allow_suggestions,
    can_admin,
    can_edit,
    can_export,
    can_review,
    can_upload,
    copy_policy,
    merge_policy,
)
from server.store import CHUNK, ConflictError, Store
from server.tracking import register_tracking_routes
from server.providers import register_provider_routes
from server.season import register_season_routes
from server.proposals import register_proposal_routes
from server.positions import register_positions_routes
from server.footage import missing_message, record_upload, register_footage_routes, require_team_review
from server.imports import receive_film
from server.jobs import record_reel, register_jobs_routes
from server import vision_bridge
from vision.padding import MAX_PADDING_SECONDS, pad_intervals

SIDES = {"home", "away"}
WRITE_METHODS = {"POST", "PUT", "PATCH", "DELETE"}
PUBLIC_ROUTES = {
    ("GET", "/api/session"),
    ("POST", "/api/club/setup"),
    ("POST", "/api/login"),
    ("POST", "/api/logout"),
    ("GET", "/api/clubs"),
}

ROOT = Path(__file__).resolve().parent.parent
WEB_DIST = ROOT / "web" / "dist"


def data_dir() -> Path:
    return Path(os.environ.get("BEHIND6_DATA", ROOT / "data"))


def club_mode_enabled(root: Path) -> bool:
    db_path = Path(root) / "club.sqlite"
    if not db_path.is_file():
        return False
    try:
        conn = sqlite3.connect(db_path)
        try:
            row = conn.execute("SELECT value FROM meta WHERE key = 'mode'").fetchone()
        finally:
            conn.close()
    except sqlite3.Error:
        return False
    return bool(row and row[0] == "club")


def create_app(store: Store | None = None) -> FastAPI:
    app = FastAPI(title="Behind 6")
    if store is None:
        root = data_dir()
        store = Store(root, seed_sample=not club_mode_enabled(root))
    else:
        root = Path(store.data_dir)
    hub = ClubHub(root, store, sample_dir=store.sample_dir)
    app.state.store = store
    app.state.hub = hub

    def bind_request(request: Request, public: bool = False) -> dict:
        token = request.cookies.get(COOKIE_NAME)
        if hub.mode() == "local":
            ctx = {
                "mode": "local",
                "local": True,
                "store": hub.local_store,
                "session": None,
                "role": None,
                "policy": copy_policy(LOCAL_POLICY),
            }
            request.state.club = ctx
            return ctx
        session = hub.auth.resolve_session(token)
        if session is None:
            if public:
                ctx = {
                    "mode": "club",
                    "local": False,
                    "store": None,
                    "session": None,
                    "role": None,
                    "policy": copy_policy(LOGGED_OUT_POLICY),
                }
                request.state.club = ctx
                return ctx
            raise HTTPException(status_code=401, detail="Sign in required")
        policy = hub.auth.get_policy_row(session["clubId"]) or copy_policy(DEFAULT_CLUB_POLICY)
        ctx = {
            "mode": "club",
            "local": False,
            "store": hub.store_for_club(session["clubId"]),
            "session": session,
            "role": session["role"],
            "policy": copy_policy(policy),
        }
        request.state.club = ctx
        return ctx

    def current_ctx(request: Request) -> dict:
        ctx = getattr(request.state, "club", None)
        if ctx is None:
            ctx = bind_request(request)
        return ctx

    def resolve_store(request: Request) -> Store:
        ctx = current_ctx(request)
        store_obj = ctx.get("store")
        if store_obj is None:
            raise HTTPException(status_code=401, detail="Sign in required")
        return store_obj

    def require_access(request: Request, action: str) -> None:
        ctx = current_ctx(request)
        if ctx["local"]:
            return
        if ctx["session"] is None:
            raise HTTPException(status_code=401, detail="Sign in required")
        role = ctx["role"]
        policy = ctx["policy"]
        if action == "read":
            return
        if action == "edit":
            if not can_edit(role):
                raise HTTPException(status_code=403, detail="Coach or admin required")
            return
        if action == "review":
            if not can_review(role):
                raise HTTPException(status_code=403, detail="Coach or admin required")
            return
        if action == "upload":
            if not can_upload(role, policy):
                raise HTTPException(status_code=403, detail="Upload is not allowed")
            return
        if action == "export":
            if not can_export(role, policy):
                raise HTTPException(status_code=403, detail="Export is not allowed")
            return
        if action == "admin":
            if not can_admin(role):
                raise HTTPException(status_code=403, detail="Admin required")
            return
        if action == "owner":
            if not ctx["session"].get("owner"):
                raise HTTPException(status_code=403, detail="Owner required")
            return
        raise HTTPException(status_code=500, detail="Unknown action")

    def session_payload(request: Request) -> dict:
        ctx = current_ctx(request)
        if ctx["local"]:
            return {
                "mode": "local",
                "user": None,
                "club": None,
                "owner": True,
                "policy": copy_policy(LOCAL_POLICY),
            }
        session = ctx["session"]
        if session is None:
            return {
                "mode": "club",
                "user": None,
                "club": None,
                "owner": False,
                "policy": copy_policy(LOGGED_OUT_POLICY),
            }
        return {
            "mode": "club",
            "user": {"id": session["memberId"], "name": session["name"], "role": session["role"]},
            "club": {"id": session["clubId"], "name": session["clubName"]},
            "owner": bool(session["owner"]),
            "policy": copy_policy(ctx["policy"]),
        }

    def set_session_cookie(response: Response, token: str, request: Request) -> None:
        response.set_cookie(
            COOKIE_NAME,
            token,
            httponly=True,
            samesite="lax",
            path="/",
            max_age=SESSION_DAYS * 86400,
            secure=request.url.scheme == "https",
        )

    def require_club_mode() -> None:
        if hub.mode() != "club":
            raise HTTPException(status_code=400, detail="Club mode is not enabled")

    def attach_session(request: Request, token: str) -> None:
        session = hub.auth.resolve_session(token)
        if session is None:
            raise HTTPException(status_code=401, detail="Sign in required")
        policy = hub.auth.get_policy_row(session["clubId"]) or copy_policy(DEFAULT_CLUB_POLICY)
        request.state.club = {
            "mode": "club",
            "local": False,
            "store": hub.store_for_club(session["clubId"]),
            "session": session,
            "role": session["role"],
            "policy": copy_policy(policy),
        }

    @app.middleware("http")
    async def club_guard(request: Request, call_next):
        path = request.url.path
        if path.startswith("/api"):
            if request.method in WRITE_METHODS and not same_origin(request):
                return JSONResponse(status_code=403, content={"detail": "Cross origin write blocked"})
            public = (request.method, path) in PUBLIC_ROUTES
            try:
                bind_request(request, public=public)
            except HTTPException as exc:
                return JSONResponse(status_code=exc.status_code, content={"detail": exc.detail})
        return await call_next(request)

    @app.get("/api/session")
    def get_session(request: Request):
        return session_payload(request)

    @app.post("/api/club/setup")
    async def setup_club(request: Request):
        body = await read_json(request, "Setup body must be JSON")
        if hub.mode() != "local":
            raise HTTPException(status_code=409, detail="Club mode is already enabled")
        try:
            club, owner = hub.setup_first_club(
                body.get("clubName"),
                body.get("name"),
                body.get("password"),
            )
        except RuntimeError as exc:
            raise HTTPException(status_code=409, detail=str(exc)) from exc
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        token = hub.auth.create_session(owner["id"], club["id"])
        attach_session(request, token)
        response = JSONResponse(session_payload(request))
        set_session_cookie(response, token, request)
        return response

    @app.post("/api/login")
    async def login(request: Request):
        require_club_mode()
        body = await read_json(request, "Login body must be JSON")
        club_id = body.get("clubId")
        name = body.get("name")
        password = body.get("password")
        if not isinstance(club_id, str) or not isinstance(name, str) or not isinstance(password, str):
            raise HTTPException(status_code=400, detail="clubId, name and password are required")
        member = hub.auth.authenticate(club_id, name, password)
        if member is None:
            raise HTTPException(status_code=401, detail="Invalid club, name or password")
        token = hub.auth.create_session(member["id"], club_id)
        attach_session(request, token)
        response = JSONResponse(session_payload(request))
        set_session_cookie(response, token, request)
        return response

    @app.post("/api/logout")
    def logout(request: Request):
        hub.auth.delete_session(request.cookies.get(COOKIE_NAME))
        response = JSONResponse({"ok": True})
        response.delete_cookie(COOKIE_NAME, path="/")
        return response

    @app.get("/api/clubs")
    def list_clubs():
        return {"clubs": hub.auth.list_clubs()}

    @app.post("/api/clubs")
    async def create_club(request: Request):
        require_club_mode()
        require_access(request, "admin")
        body = await read_json(request, "Club body must be JSON")
        try:
            club, _owner = hub.create_isolated_club(
                body.get("clubName"),
                body.get("name"),
                body.get("password"),
            )
        except RuntimeError as exc:
            raise HTTPException(status_code=409, detail=str(exc)) from exc
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        return {"id": club["id"], "name": club["name"]}

    @app.get("/api/members")
    def list_members(request: Request):
        require_club_mode()
        require_access(request, "read")
        club_id = current_ctx(request)["session"]["clubId"]
        return {"members": hub.auth.list_members(club_id)}

    @app.post("/api/members")
    async def create_member(request: Request):
        require_club_mode()
        require_access(request, "admin")
        body = await read_json(request, "Member body must be JSON")
        club_id = current_ctx(request)["session"]["clubId"]
        try:
            member = hub.auth.add_member(
                club_id,
                body.get("name"),
                body.get("password"),
                body.get("role"),
            )
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        club = hub.auth.get_club(club_id)
        return public_member(member, None if club is None else club["ownerId"])

    @app.patch("/api/members/{member_id}")
    async def patch_member(member_id: str, request: Request):
        require_club_mode()
        require_access(request, "admin")
        if not is_safe_id(member_id):
            raise HTTPException(status_code=400, detail="Invalid member id")
        body = await read_json(request, "Member body must be JSON")
        club_id = current_ctx(request)["session"]["clubId"]
        try:
            member = hub.auth.update_member(club_id, member_id, body)
        except KeyError as exc:
            raise HTTPException(status_code=404, detail="Unknown member") from exc
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        club = hub.auth.get_club(club_id)
        return public_member(member, None if club is None else club["ownerId"])

    @app.post("/api/club/transfer")
    async def transfer_club(request: Request):
        require_club_mode()
        require_access(request, "owner")
        body = await read_json(request, "Transfer body must be JSON")
        member_id = body.get("memberId")
        if not isinstance(member_id, str) or not is_safe_id(member_id):
            raise HTTPException(status_code=400, detail="Invalid member id")
        club_id = current_ctx(request)["session"]["clubId"]
        try:
            hub.auth.transfer_owner(club_id, member_id)
        except KeyError as exc:
            raise HTTPException(status_code=404, detail="Unknown member") from exc
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        bind_request(request)
        return session_payload(request)

    @app.patch("/api/policy")
    async def patch_policy(request: Request):
        require_club_mode()
        require_access(request, "admin")
        body = await read_json(request, "Policy body must be JSON")
        club_id = current_ctx(request)["session"]["clubId"]
        current = hub.auth.get_policy_row(club_id)
        if current is None:
            raise HTTPException(status_code=404, detail="Unknown club")
        try:
            merged = merge_policy(current, body)
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        saved = hub.auth.save_policy(club_id, merged)
        current_ctx(request)["policy"] = copy_policy(saved)
        return saved

    @app.get("/api/playlists")
    def list_playlists(request: Request):
        require_club_mode()
        require_access(request, "read")
        session = current_ctx(request)["session"]
        return {"playlists": hub.auth.list_playlists(session["clubId"], session["memberId"])}

    @app.post("/api/playlists")
    async def create_playlist(request: Request):
        require_club_mode()
        require_access(request, "read")
        body = await read_json(request, "Playlist body must be JSON")
        try:
            playlist = parse_playlist(body)
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        session = current_ctx(request)["session"]
        return hub.auth.add_playlist(session["clubId"], session["memberId"], playlist)

    @app.get("/api/playlists/{playlist_id}")
    def get_playlist(playlist_id: str, request: Request):
        require_club_mode()
        require_access(request, "read")
        if not is_safe_id(playlist_id):
            raise HTTPException(status_code=400, detail="Invalid playlist id")
        session = current_ctx(request)["session"]
        playlist = hub.auth.get_playlist(session["clubId"], session["memberId"], playlist_id)
        if playlist is None:
            raise HTTPException(status_code=404, detail="Unknown playlist")
        return playlist

    @app.delete("/api/playlists/{playlist_id}")
    def delete_playlist(playlist_id: str, request: Request):
        require_club_mode()
        require_access(request, "read")
        if not is_safe_id(playlist_id):
            raise HTTPException(status_code=400, detail="Invalid playlist id")
        session = current_ctx(request)["session"]
        deleted = hub.auth.delete_playlist(session["clubId"], session["memberId"], playlist_id)
        if not deleted:
            raise HTTPException(status_code=404, detail="Unknown playlist")
        return {"ok": True}

    @app.get("/api/corrections")
    def list_corrections(request: Request):
        require_club_mode()
        require_access(request, "read")
        ctx = current_ctx(request)
        session = ctx["session"]
        member_id = None if can_review(ctx["role"]) else session["memberId"]
        return {"corrections": hub.auth.list_corrections(session["clubId"], member_id)}

    @app.post("/api/corrections")
    async def create_correction(request: Request):
        require_club_mode()
        require_access(request, "read")
        body = await read_json(request, "Correction body must be JSON")
        rally_id = body.get("rallyId")
        note = body.get("note")
        patch = body.get("patch")
        if not isinstance(rally_id, str) or not rally_id.strip():
            raise HTTPException(status_code=400, detail="rallyId is required")
        if not isinstance(note, str) or not note.strip():
            raise HTTPException(status_code=400, detail="note is required")
        if patch is not None and not isinstance(patch, dict):
            raise HTTPException(status_code=400, detail="patch must be an object")
        session = current_ctx(request)["session"]
        return hub.auth.add_correction(
            session["clubId"],
            session["memberId"],
            rally_id.strip(),
            note.strip(),
            patch,
        )

    @app.patch("/api/corrections/{correction_id}")
    async def patch_correction(correction_id: str, request: Request):
        require_club_mode()
        require_access(request, "review")
        if not is_safe_id(correction_id):
            raise HTTPException(status_code=400, detail="Invalid correction id")
        body = await read_json(request, "Correction body must be JSON")
        club_id = current_ctx(request)["session"]["clubId"]
        try:
            return hub.auth.set_correction_status(club_id, correction_id, body.get("status"))
        except KeyError as exc:
            raise HTTPException(status_code=404, detail="Unknown correction") from exc
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

    @app.get("/api/project")
    def get_project(request: Request):
        require_access(request, "read")
        return resolve_store(request).get_project()

    @app.put("/api/project")
    async def put_project(request: Request):
        require_access(request, "edit")
        try:
            body = await request.json()
        except Exception as exc:
            raise HTTPException(status_code=400, detail="Project body must be JSON") from exc
        try:
            return resolve_store(request).put_project(body)
        except ConflictError as exc:
            return JSONResponse(
                status_code=409,
                content={"detail": "stale revision", "revision": exc.revision},
            )
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

    @app.get("/api/history")
    def get_history(request: Request):
        require_access(request, "read")
        return {"revisions": resolve_store(request).list_history()}

    @app.get("/api/history/{revision}")
    def get_history_revision(revision: int, request: Request):
        require_access(request, "read")
        snapshot = resolve_store(request).get_history(revision)
        if snapshot is None:
            raise HTTPException(status_code=404, detail="Unknown revision")
        return snapshot

    @app.get("/api/report")
    def get_report(request: Request, setId: str):
        require_access(request, "read")
        project = resolve_store(request).get_project()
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
        request: Request,
        setId: str | None = None,
        rotationTeam: str = "home",
        rotation: int | None = None,
    ):
        require_access(request, "read")
        if rotationTeam not in SIDES:
            raise HTTPException(status_code=400, detail="rotationTeam must be home or away")
        if rotation is not None and rotation not in (1, 2, 3, 4, 5, 6):
            raise HTTPException(status_code=400, detail="rotation must be 1 through 6")
        project = resolve_store(request).get_project()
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
            "warnings": rule_warnings(project, setId),
        }

    @app.post("/api/video")
    async def post_video(request: Request, file: UploadFile = File(...)):
        require_access(request, "upload")
        return await receive_film(resolve_store(request), file)

    @app.get("/api/video/{video_id}/timing")
    def get_video_timing(video_id: str, request: Request):
        require_access(request, "read")
        if not is_safe_id(video_id):
            raise HTTPException(status_code=400, detail="Invalid video id")
        media = resolve_store(request).get_media(video_id)
        if media is None:
            raise HTTPException(status_code=404, detail="Unknown video")
        return {"times": media["times"], "duration": media["duration"], "fps": media["fps"]}

    @app.get("/api/video/{video_id}")
    def get_video(video_id: str, request: Request):
        require_access(request, "read")
        if not is_safe_id(video_id):
            raise HTTPException(status_code=400, detail="Invalid video id")
        path = resolve_store(request).playback_path(video_id)
        if path is None or not path.is_file():
            raise HTTPException(status_code=404, detail="Unknown video")
        return range_file(path, request, "video/mp4")

    @app.post("/api/suggestions")
    async def post_suggestions(
        request: Request,
        videoId: str = Form(...),
        file: UploadFile | None = File(None),
        padding: float = Form(0),
    ):
        require_access(request, "review")
        if not 0 <= padding <= MAX_PADDING_SECONDS:
            raise HTTPException(status_code=400, detail=f"Cut padding must be between 0 and {MAX_PADDING_SECONDS:g} seconds")
        ctx = current_ctx(request)
        has_file = file is not None and bool(file.filename)
        if not allow_suggestions(ctx["policy"], has_file=has_file, local=ctx["local"]):
            raise HTTPException(status_code=403, detail="Rally suggestions are disabled")
        if not is_safe_id(videoId):
            raise HTTPException(status_code=400, detail="Invalid video id")
        store_obj = resolve_store(request)
        media = store_obj.get_media(videoId)
        source = store_obj.source_path(videoId)
        if media is None or source is None or not source.is_file():
            raise HTTPException(status_code=404, detail=missing_message(store_obj, videoId))
        proposal = None
        if has_file:
            try:
                proposal = store_obj.proposal_path(file.filename)
            except ValueError as exc:
                raise HTTPException(status_code=400, detail=str(exc)) from exc
            with proposal.open("wb") as handle:
                while True:
                    chunk = await file.read(CHUNK)
                    if not chunk:
                        break
                    handle.write(chunk)
            record_upload(store_obj, videoId, proposal)
        try:
            intervals = await run_in_threadpool(
                vision_bridge.suggest, source, media["times"], media["duration"], proposal
            )
        except Exception as exc:
            raise HTTPException(status_code=400, detail=f"Could not suggest rallies: {exc}") from exc
        cleaned = []
        for item in intervals or []:
            cleaned.append({"start": float(item["start"]), "end": float(item["end"])})
        if padding:
            padded = pad_intervals([{"id": index, **item} for index, item in enumerate(cleaned)], padding, media["duration"])
            cleaned = [{"start": item["start"], "end": item["end"]} for item in padded]
        return {"intervals": cleaned}

    @app.post("/api/reel")
    async def post_reel(request: Request):
        require_access(request, "export")
        body = await read_json(request, "Reel body must be JSON")
        video_id = body.get("videoId")
        if not isinstance(video_id, str) or not is_safe_id(video_id):
            raise HTTPException(status_code=400, detail="Invalid video id")
        require_team_review(request, resolve_store(request), video_id)
        intervals = body.get("intervals") or []
        try:
            before = float(body.get("before") or 0)
            after = float(body.get("after") or 0)
        except (TypeError, ValueError) as exc:
            raise HTTPException(status_code=400, detail="before and after must be numbers of seconds") from exc
        try:
            saved = await run_in_threadpool(
                resolve_store(request).save_reel, video_id, intervals, before, after
            )
        except FileNotFoundError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc
        except Exception as exc:
            raise HTTPException(status_code=400, detail=f"Could not render reel: {exc}") from exc
        session = current_ctx(request)["session"]
        record_reel(
            resolve_store(request), saved["reelId"], video_id, intervals, before, after,
            None if session is None else session["memberId"],
        )
        return {"url": saved["url"], "manifestUrl": saved["manifestUrl"]}

    @app.get("/api/reel/{reel_id}")
    def get_reel(reel_id: str, request: Request):
        require_access(request, "read")
        if not is_safe_id(reel_id):
            raise HTTPException(status_code=400, detail="Invalid reel id")
        path = resolve_store(request).reel_file(reel_id, manifest=False)
        if path is None or not path.is_file():
            raise HTTPException(status_code=404, detail="Unknown reel")
        return FileResponse(path, media_type="video/mp4", filename="reel.mp4")

    @app.get("/api/reel/{reel_id}/manifest")
    def get_reel_manifest(reel_id: str, request: Request):
        require_access(request, "read")
        if not is_safe_id(reel_id):
            raise HTTPException(status_code=400, detail="Invalid reel id")
        path = resolve_store(request).reel_file(reel_id, manifest=True)
        if path is None or not path.is_file():
            raise HTTPException(status_code=404, detail="Unknown reel")
        return FileResponse(path, media_type="application/json", filename="manifest.json")

    @app.post("/api/calibrate")
    async def post_calibrate(request: Request):
        require_access(request, "review")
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

    try:
        from server.transfer import register_transfer_routes
    except ImportError:
        register_transfer_routes = None
    if register_transfer_routes is not None:
        register_transfer_routes(app, resolve_store, require_access)

    register_tracking_routes(app, resolve_store, require_access)
    register_provider_routes(app, resolve_store, require_access)
    register_season_routes(app, resolve_store, require_access)
    register_proposal_routes(app, resolve_store, require_access)
    register_positions_routes(app, resolve_store, require_access)
    register_jobs_routes(app, resolve_store, require_access)
    register_footage_routes(app, resolve_store, require_access)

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

    app.state.resolve_store = resolve_store
    app.state.require_access = require_access
    return app


async def read_json(request: Request, message: str) -> dict:
    try:
        body = await request.json()
    except Exception as exc:
        raise HTTPException(status_code=400, detail=message) from exc
    if not isinstance(body, dict):
        raise HTTPException(status_code=400, detail=message)
    return body


def parse_playlist(body: dict) -> dict:
    name = body.get("name")
    video_id = body.get("videoId")
    intervals = body.get("intervals")
    if not isinstance(name, str) or not name.strip():
        raise ValueError("Playlist name is required")
    if not isinstance(video_id, str) or not is_safe_id(video_id):
        raise ValueError("Invalid video id")
    if not isinstance(intervals, list) or not intervals:
        raise ValueError("Playlist intervals are required")
    cleaned = []
    for item in intervals:
        if not isinstance(item, dict):
            raise ValueError("Each interval must be an object")
        interval_id = item.get("id")
        if not isinstance(interval_id, str) or not interval_id:
            raise ValueError("Each interval needs an id")
        try:
            start = float(item["start"])
            end = float(item["end"])
        except (KeyError, TypeError, ValueError) as exc:
            raise ValueError("Each interval needs start and end") from exc
        cleaned.append({"id": interval_id, "start": start, "end": end})
    before = float(body.get("before") or 0)
    after = float(body.get("after") or 0)
    return {
        "name": name.strip(),
        "videoId": video_id,
        "intervals": cleaned,
        "before": before,
        "after": after,
    }


def same_origin(request: Request) -> bool:
    origin = request.headers.get("origin")
    referer = request.headers.get("referer")
    candidate = origin or referer
    if not candidate:
        return True
    parsed = urlparse(candidate)
    host = request.headers.get("host") or request.url.netloc
    if not parsed.netloc or parsed.netloc != host:
        return False
    return True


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
