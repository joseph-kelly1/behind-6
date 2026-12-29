"""A backup that cannot be restored is refused before any film or record changes."""

import json
import zipfile

import pytest

from server.proposals import export_proposals
from server.test_transfer_restore import make_client, make_store
from server.transfer_archive import ROOT_PREFIX, sha256_bytes, write_backup_zip

SUGGESTION = {
    "id": "sug-1", "set_id": "set-1", "rally_id": "r1", "kind": "contact", "model": "m", "model_version": "1",
    "input_digest": "d", "event_id": "e1", "camera": "end", "confidence": 0.5, "status": "open",
    "proposed": json.dumps({"time": 3.0, "skill": "attack", "team": "home", "playerId": None}),
    "evidence": json.dumps({"cue": None}), "decided_by": None, "decided_at": None, "decision_seq": None,
    "final": None, "seconds": None, "contact_id": None, "previous": None, "created_at": "2026-01-01T00:00:00Z",
}
RUN = {
    "set_id": "set-1", "input_digest": "d", "model": "m", "model_version": "1", "camera": "end",
    "start": 1.0, "end": 9.0, "created_at": "2026-01-01T00:00:00Z",
}


@pytest.fixture(scope="module")
def backup(tmp_path_factory):
    folder = tmp_path_factory.mktemp("backup")
    path = folder / "good.zip"
    write_backup_zip(path, make_store(folder / "source"), include_media=True)
    return path


def rewrite(backup, target, name, change):
    with zipfile.ZipFile(backup) as source:
        files = {info.filename.removeprefix(ROOT_PREFIX): source.read(info) for info in source.infolist()}
    payload = json.loads(files[name])
    change(payload)
    files[name] = json.dumps(payload).encode()
    manifest = json.loads(files["manifest.json"])
    manifest["checksums"][name] = sha256_bytes(files[name])
    files["manifest.json"] = json.dumps(manifest).encode()
    with zipfile.ZipFile(target, "w") as archive:
        for member, data in files.items():
            archive.writestr(ROOT_PREFIX + member, data)
    return target


def state(store):
    with store.connect() as conn:
        media = [row["video_id"] for row in conn.execute("SELECT video_id FROM media")]
    folders = sorted(path.name for path in store.media_dir.iterdir())
    return store.get_project(), media, folders, export_proposals(store)


def suggestions(*rows, runs=(RUN,)):
    return "proposals.json", lambda payload: payload.update(proposals=list(rows), proposal_runs=list(runs))


def row(**fields):
    return {**SUGGESTION, **fields}


def proposed(**fields):
    return row(proposed=json.dumps({**json.loads(SUGGESTION["proposed"]), **fields}))


def footage(**fields):
    return "footage.json", lambda payload: payload["films"][0].update(fields)


def film(**fields):
    return "media.json", lambda payload: payload["videos"][0].update(fields)


BAD = {
    "duplicate suggestion id": suggestions(row(), row(event_id="e2")),
    "duplicate suggestion event": suggestions(row(), row(id="sug-2")),
    "duplicate run": suggestions(row(), runs=(RUN, RUN)),
    "text time": suggestions(proposed(time="3.0")),
    "unknown skill": suggestions(proposed(skill="spike")),
    "list team": suggestions(proposed(team=[])),
    "no camera": suggestions(row(camera=None)),
    "text confidence": suggestions(row(confidence="high")),
    "huge decision order": suggestions(row(decision_seq=10**30)),
    "unknown status": suggestions(row(status="maybe")),
    "text final time": suggestions(row(status="accepted", final=json.dumps({"time": "x", "skill": "dig"}))),
    "list evidence": suggestions(row(evidence="[]")),
    "text run start": suggestions(row(), runs=({**RUN, "start": "one"},)),
    "surrogate footage name": footage(name="\ud800"),
    "surrogate footage import time": footage(imported_at="\ud800"),
    "text film duration": film(duration="long"),
    "text frame times": film(times=["a"]),
    "film name outside its folder": film(playbackName=".."),
    "huge history revision": ("history.json", lambda payload: payload["revisions"][0].update(revision=10**30)),
}


@pytest.mark.parametrize("name,change", BAD.values(), ids=BAD.keys())
def test_a_bad_backup_changes_nothing(tmp_path, backup, name, change):
    store = make_store(tmp_path / "dest")
    client = make_client(store)
    before = state(store)
    client._transport.raise_server_exceptions = False
    with rewrite(backup, tmp_path / "bad.zip", name, change).open("rb") as handle:
        response = client.post(
            "/api/restore",
            data={"revision": str(before[0]["revision"])},
            files={"file": ("backup.zip", handle, "application/zip")},
        )
    assert response.status_code == 400, response.text
    assert state(store) == before


def test_a_backup_with_good_suggestions_still_restores(tmp_path, backup):
    store = make_store(tmp_path / "dest")
    name, change = suggestions(row(), row(id="sug-2", event_id="e2", status="rejected", decision_seq=1, seconds=4))
    with rewrite(backup, tmp_path / "good.zip", name, change).open("rb") as handle:
        response = make_client(store).post(
            "/api/restore",
            data={"revision": str(store.get_project()["revision"])},
            files={"file": ("backup.zip", handle, "application/zip")},
        )
    assert response.status_code == 200, response.text
    assert len(export_proposals(store)["proposals"]) == 2
