"""Tournament match import and season report routes."""

from __future__ import annotations

import json
from contextlib import contextmanager
from uuid import uuid4

from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import Response

from scoring.season import project_digest, season_report
from scoring.season_analysis import analysis, contributing_plays, match_rows, parse_date, select
from server.season_csv import build_season_csv
from server.validate import validate_project


def register_season_routes(app: FastAPI, resolve_store, require_access) -> None:
    @contextmanager
    def database(store, write: bool = False):
        """One transaction. A write holds SQLite's lock, so a second server process waits its turn."""
        conn = store.connect()
        conn.isolation_level = None
        try:
            conn.execute("CREATE TABLE IF NOT EXISTS season_data (id INTEGER PRIMARY KEY CHECK (id = 1), body TEXT NOT NULL)")
            if write:
                conn.execute("BEGIN IMMEDIATE")
            yield conn
            if write:
                conn.execute("COMMIT")
        finally:
            # Closing drops a transaction that did not commit.
            conn.close()

    def load(conn) -> dict:
        row = conn.execute("SELECT body FROM season_data WHERE id = 1").fetchone()
        if row is None:
            return {"version": 1, "entries": [], "aliases": {}}
        try:
            data = json.loads(row["body"])
            if data.get("version") != 1 or not isinstance(data.get("entries"), list):
                raise ValueError
            return data
        except (ValueError, TypeError) as exc:
            raise HTTPException(status_code=500, detail="Season data is damaged") from exc

    def save(conn, data: dict) -> None:
        body = json.dumps(data, ensure_ascii=False, sort_keys=True)
        conn.execute("INSERT INTO season_data (id, body) VALUES (1, ?) ON CONFLICT(id) DO UPDATE SET body = excluded.body", (body,))

    def read(store) -> dict:
        with database(store) as conn:
            return load(conn)

    def response(data: dict) -> dict:
        return {"tournaments": _tournaments(data["entries"], data.get("aliases", {})),
                "report": season_report(data["entries"], data.get("aliases", {})),
                "matchCount": len(data["entries"])}

    @app.get("/api/season")
    def get_season(request: Request):
        require_access(request, "read")
        return response(read(resolve_store(request)))

    @app.post("/api/season/import")
    async def import_season(request: Request):
        require_access(request, "edit")
        store = resolve_store(request)
        try:
            body = await request.json()
        except Exception as exc:
            raise HTTPException(status_code=400, detail="Import body must be JSON") from exc
        if not isinstance(body, dict):
            raise HTTPException(status_code=400, detail="Import body must be an object")
        incoming = body.get("imports", [])
        if not isinstance(incoming, list) or len(incoming) > 1000:
            raise HTTPException(status_code=400, detail="imports must be a list of at most 1000 projects")
        aliases = body.get("playerAliases", {})
        if not isinstance(aliases, dict) or any(not isinstance(k, str) or (v is not None and not isinstance(v, str)) for k, v in aliases.items()):
            raise HTTPException(status_code=400, detail="playerAliases must map strings to player IDs or null")
        tournament = body.get("tournament", "Unassigned tournament")
        if not isinstance(tournament, str) or not tournament.strip():
            raise HTTPException(status_code=400, detail="tournament must be a nonempty string")
        prepared = []
        for item in incoming:
            if not isinstance(item, dict):
                raise HTTPException(status_code=400, detail="Each import needs a project object")
            project = item.get("project")
            try:
                validate_project(project)
            except (ValueError, TypeError) as exc:
                raise HTTPException(status_code=400, detail=str(exc)) from exc
            key = item.get("matchKey") or project_digest(project)
            source_name = item.get("sourceName")
            if not isinstance(key, str) or not key.strip() or len(key) > 200:
                raise HTTPException(status_code=400, detail="matchKey must be a nonempty string")
            if source_name is not None and (not isinstance(source_name, str) or len(source_name) > 255):
                raise HTTPException(status_code=400, detail="sourceName must be a short string")
            clean = dict(project)
            clean["sets"] = [{k: v for k, v in item_set.items() if k != "videoId"} | {"videoId": None} for item_set in project["sets"]]
            prepared.append({"matchKey": key, "project": clean, "sourceName": source_name, "tournament": tournament.strip(),
                             "digest": project_digest(clean)})
        if body.get("updateCurrentProject") is True:
            project = store.get_project()
            clean = dict(project)
            clean["sets"] = [{**set_obj, "videoId": None} for set_obj in project.get("sets", [])]
            prepared.append({"matchKey": "current-project", "project": clean, "sourceName": project.get("name"),
                             "tournament": tournament.strip(), "digest": project_digest(clean)})
        current_digest = None
        if prepared:
            with store.connect() as conn:
                current_row = conn.execute("SELECT body FROM project WHERE id = 1").fetchone()
            if current_row is not None:
                current_project = json.loads(current_row["body"])
                current_digest = project_digest({**current_project, "sets": [{**item, "videoId": None} for item in current_project.get("sets", [])]})
        if current_digest:
            prepared = [({**entry, "matchKey": "current-project"} if entry["digest"] == current_digest else entry) for entry in prepared]
        with database(store, write=True) as conn:
            data = load(conn)
            for alias_key, canonical_id in aliases.items():
                if canonical_id is None:
                    data["aliases"].pop(alias_key, None)
                else:
                    data["aliases"][alias_key] = canonical_id
            by_key = {entry["matchKey"]: entry for entry in data["entries"]}
            used_ids = {entry.get("id") for entry in data["entries"]}
            imported, updated, skipped = [], [], []
            for entry in prepared:
                old = by_key.get(entry["matchKey"])
                if old and old.get("digest") == entry["digest"] and old.get("tournament") == entry["tournament"]:
                    skipped.append(entry["matchKey"])
                    continue
                match_id = old["id"] if old else f"match-{uuid4().hex}"
                while not old and match_id in used_ids:
                    match_id = f"match-{uuid4().hex}"
                if not old:
                    used_ids.add(match_id)
                new = {"id": match_id, "matchKey": entry["matchKey"],
                       "sourceName": entry["sourceName"], "tournament": entry["tournament"], "digest": entry["digest"],
                       "playedAt": old.get("playedAt") if old else None, "project": entry["project"]}
                by_key[entry["matchKey"]] = new
                (updated if old else imported).append(entry["matchKey"])
            if len(by_key) > 1000:
                raise HTTPException(status_code=400, detail="A season can contain at most 1000 matches")
            data["entries"] = list(by_key.values())
            if prepared or aliases:
                try:
                    response(data)
                    json.dumps(data, ensure_ascii=False)
                except (ValueError, TypeError, KeyError) as exc:
                    raise HTTPException(status_code=400, detail="Season import cannot be summarized") from exc
                save(conn, data)
            result = response(data)
            return {"imported": imported, "updated": updated, "skipped": skipped, **result}

    def stored(request: Request) -> dict:
        return read(resolve_store(request))

    @app.get("/api/season/analysis")
    def season_analysis(request: Request):
        require_access(request, "read")
        filters = _filters(request)
        data = stored(request)
        return analysis(data["entries"], data.get("aliases", {}), filters)

    @app.get("/api/season/plays")
    def season_plays(request: Request, measure: str, of: str = ""):
        require_access(request, "read")
        filters = _filters(request)
        data = stored(request)
        found = contributing_plays(data["entries"], data.get("aliases", {}), filters, measure, of)
        if found is None:
            raise HTTPException(status_code=400, detail="That measure does not exist")
        return found

    @app.get("/api/season/export.csv")
    def season_csv(request: Request):
        require_access(request, "export")
        filters = _filters(request)
        if not filters.get("team"):
            raise HTTPException(status_code=400, detail="Choose your team before you export CSV")
        data = stored(request)
        selection = select(data["entries"], data.get("aliases", {}), filters)
        report = analysis(data["entries"], data.get("aliases", {}), filters, selection)
        report["teamMatchRows"] = match_rows(selection, "")
        return Response(build_season_csv(report, filters), media_type="text/csv; charset=utf-8",
                        headers={"Content-Disposition": 'attachment; filename="behind6-season.csv"'})

    @app.post("/api/season/date")
    async def set_match_date(request: Request):
        require_access(request, "edit")
        store = resolve_store(request)
        try:
            body = await request.json()
        except Exception as exc:
            raise HTTPException(status_code=400, detail="Date body must be JSON") from exc
        if not isinstance(body, dict) or not isinstance(body.get("matchKey"), str):
            raise HTTPException(status_code=400, detail="matchKey must name a season match")
        played = body.get("playedAt")
        if played is not None and parse_date(played) != played:
            raise HTTPException(status_code=400, detail="Enter the date as YYYY-MM-DD")
        with database(store, write=True) as conn:
            data = load(conn)
            entry = next((item for item in data["entries"] if item["matchKey"] == body["matchKey"]), None)
            if entry is None:
                raise HTTPException(status_code=404, detail="That match is not in the season")
            entry["playedAt"] = played
            save(conn, data)
        return {"matchKey": entry["matchKey"], "playedAt": played}

    @app.post("/api/season/export")
    def export_season(request: Request):
        require_access(request, "export")
        return {"format": "behind6-season", **read(resolve_store(request))}

    @app.post("/api/season/restore")
    async def restore_season(request: Request):
        require_access(request, "admin")
        store = resolve_store(request)
        try:
            body = await request.json()
        except Exception as exc:
            raise HTTPException(status_code=400, detail="Season bundle must be JSON") from exc
        if not isinstance(body, dict) or body.get("format") != "behind6-season" or body.get("version") != 1:
            raise HTTPException(status_code=400, detail="Unsupported season bundle")
        entries = body.get("entries")
        if not isinstance(entries, list) or len(entries) > 1000:
            raise HTTPException(status_code=400, detail="Season bundle entries are invalid")
        seen_keys = set()
        seen_ids = set()
        for entry in entries:
            if not isinstance(entry, dict) or not isinstance(entry.get("matchKey"), str) or not entry["matchKey"].strip():
                raise HTTPException(status_code=400, detail="Season bundle match is invalid")
            if entry["matchKey"] in seen_keys or not isinstance(entry.get("id"), str) or not entry["id"].strip() or entry["id"] in seen_ids:
                raise HTTPException(status_code=400, detail="Season bundle contains duplicate or missing match identity")
            seen_keys.add(entry["matchKey"])
            seen_ids.add(entry["id"])
            if not isinstance(entry.get("tournament"), str) or not entry["tournament"].strip():
                raise HTTPException(status_code=400, detail="Season bundle tournament is invalid")
            if entry.get("playedAt") is not None and not isinstance(entry.get("playedAt"), str):
                raise HTTPException(status_code=400, detail="Season bundle playedAt must be a string or null")
            try:
                validate_project(entry.get("project"))
            except (ValueError, TypeError) as exc:
                raise HTTPException(status_code=400, detail=str(exc)) from exc
            entry["digest"] = project_digest(entry["project"])
        data = {"version": 1, "entries": entries, "aliases": body.get("aliases", {})}
        if not isinstance(data["aliases"], dict) or any(not isinstance(key, str) or not isinstance(value, str) for key, value in data["aliases"].items()):
            raise HTTPException(status_code=400, detail="Season bundle aliases are invalid")
        with database(store, write=True) as conn:
            try:
                response(data)
                json.dumps(data, ensure_ascii=False)
            except (ValueError, TypeError, KeyError) as exc:
                raise HTTPException(status_code=400, detail="Season bundle cannot be summarized") from exc
            save(conn, data)
            return response(data)


def _filters(request: Request) -> dict:
    filters = {}
    for key in ("tournament", "team", "opponent", "player", "sets", "dateFrom", "dateTo"):
        value = request.query_params.get(key)
        if value:
            filters[key] = value
    if filters.get("sets", "all") not in ("all", "complete"):
        raise HTTPException(status_code=400, detail="sets must be all or complete")
    for key in ("dateFrom", "dateTo"):
        if key in filters and parse_date(filters[key]) != filters[key]:
            raise HTTPException(status_code=400, detail="Enter the date as YYYY-MM-DD")
    return filters


def _tournaments(entries: list[dict], aliases: dict) -> list[dict]:
    groups: dict[str, list[dict]] = {}
    for entry in entries:
        groups.setdefault(entry.get("tournament") or "Unassigned tournament", []).append(entry)
    return [{"name": name, "report": season_report(rows, aliases)} for name, rows in sorted(groups.items(), key=lambda item: item[0].casefold())]
