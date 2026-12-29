import json
import zipfile

from fastapi.testclient import TestClient

from scoring.match_stats import match_stats
from scoring.stats import verified_stats
from server.auth import COOKIE_NAME
from server.main import create_app
from server.store import Store
from server.transfer_archive import read_backup_zip, write_backup_zip
from server.transfer_restore import restore_backup
from server.vision_bridge import process_sample_dir

ORIGIN = {"Origin": "http://testserver"}
ALL_ON = {"playerTracking": True, "jerseyReading": True, "skillSuggestions": True}


def make(tmp_path):
    store = Store(tmp_path / "data", sample_dir=process_sample_dir())
    client = TestClient(create_app(store))
    assert client.patch("/api/tracking/settings", json={"enabled": ALL_ON}).status_code == 200
    return store, client


def fixture(project, times=(3.0,), skill="attack", jerseys=None):
    """One home player standing still. Each time gets one contact cue."""
    player = project["home"]["players"][0]
    frames = [
        {"time": t + step, "detections": [{"box": [90, 90, 110, 110], "jersey": player["number"], "jerseyConfidence": 0.9}]}
        for t in times for step in (0.0, 0.1)
    ]
    for frame, jersey in zip(frames, jerseys or []):
        frame["detections"][0]["jersey"] = jersey
    return {
        "lineup": [{"id": player["id"], "jersey": player["number"]}],
        "players": [player],
        "frames": frames,
        "events": [{"id": f"e{i}", "time": t, "ball": [100, 110], "cue": "ball_contact", "candidateSkill": skill}
                   for i, t in enumerate(times)],
        "labels": [],
    }


def save(client, **extra):
    project = client.get("/api/project").json()
    times = extra.pop("times", (3.0,))
    body = {"setId": "set-1", "side": "home", "fixture": fixture(project, times, extra.pop("skill", "attack")), **extra}
    response = client.post("/api/proposals", json=body)
    assert response.status_code == 200, response.text
    return response.json()


def queue(client):
    return client.get("/api/proposals", params={"setId": "set-1"}).json()["proposals"]


def decide(client, item, decision="accept", **extra):
    body = {"decision": decision, "revision": client.get("/api/project").json()["revision"], **extra}
    return client.post(f"/api/proposals/{item['id']}/decide", json=body)


def totals(project):
    return verified_stats(project), match_stats(project)["players"]


def rally_one(project):
    return project["sets"][0]["rallies"][0]


def test_saving_twice_adds_no_rows_and_a_rerun_keeps_decisions(tmp_path):
    _, client = make(tmp_path)
    assert save(client)["saved"] == 1
    assert save(client) == {"saved": 0, "alreadySaved": 1, "alreadyDecided": 0}
    assert len(queue(client)) == 1
    assert decide(client, queue(client)[0], "reject").status_code == 200
    assert save(client)["alreadySaved"] == 1
    # A second camera run has different input, so only the decision stops it.
    assert save(client, times=(3.05,)) == {"saved": 0, "alreadySaved": 0, "alreadyDecided": 1}
    assert [item["status"] for item in queue(client)] == ["rejected"]


def test_switches_gate_saving(tmp_path):
    _, client = make(tmp_path)
    client.patch("/api/tracking/settings", json={"enabled": {"skillSuggestions": False}})
    project = client.get("/api/project").json()
    response = client.post("/api/proposals", json={"setId": "set-1", "fixture": fixture(project)})
    assert response.status_code == 409
    assert queue(client) == []


def test_open_and_rejected_suggestions_leave_the_project_alone(tmp_path):
    _, client = make(tmp_path)
    before = client.get("/api/project").json()
    save(client)
    assert client.get("/api/project").json() == before
    assert decide(client, queue(client)[0], "reject").status_code == 200
    assert client.get("/api/project").json() == before


def test_accept_in_confirmed_rally_needs_consent_then_leaves_totals_until_reconfirmed(tmp_path):
    _, client = make(tmp_path)
    before = client.get("/api/project").json()
    assert rally_one(before)["confirmed"]
    save(client)
    refused = decide(client, queue(client)[0])
    assert refused.status_code == 409 and "confirmed" in refused.json()["detail"]
    assert client.get("/api/project").json() == before

    accepted = decide(client, queue(client)[0], reopenRally=True, seconds=4).json()
    project = accepted["project"]
    assert accepted["status"] == "accepted"
    assert project["revision"] == before["revision"] + 1
    assert not rally_one(project)["confirmed"]
    added = next(c for c in rally_one(project)["contacts"] if c.get("proposalId"))
    assert (added["outcome"], added.get("assist"), added["nextId"]) == ("unknown", None, None)

    # Reconfirming counts an attempt and no kill, ace or assist.
    rally_one(project)["confirmed"] = True
    mine = lambda p: next(row for row in verified_stats(p) if row["playerId"] == added["playerId"])
    assert mine(project)["attacks"] == mine(before)["attacks"] + 1
    assert mine(project)["kills"] == mine(before)["kills"]
    assert mine(project)["aces"] == mine(before)["aces"]


def test_accepted_dig_is_not_credited_as_a_successful_dig(tmp_path):
    _, client = make(tmp_path)
    before = client.get("/api/project").json()
    save(client, skill="dig")
    project = decide(client, queue(client)[0], reopenRally=True).json()["project"]
    rally_one(project)["confirmed"] = True
    digs = lambda p: sum(row["digs"] for row in verified_stats(p))
    assert digs(project) == digs(before)
    assert sum(row["digs"] for row in match_stats(project)["players"]) == sum(row["digs"] for row in match_stats(before)["players"])


def test_undo_restores_the_confirmed_rally_and_its_totals(tmp_path):
    _, client = make(tmp_path)
    before = client.get("/api/project").json()
    save(client)
    project = decide(client, queue(client)[0], reopenRally=True).json()["project"]
    undone = client.post("/api/proposals/undo", json={"setId": "set-1", "revision": project["revision"]})
    assert undone.status_code == 200
    after = undone.json()["project"]
    assert after["sets"] == before["sets"]
    assert totals(after) == totals(before)
    assert queue(client)[0]["status"] == "open"


def test_undo_leaves_a_rally_unconfirmed_when_it_changed_since(tmp_path):
    _, client = make(tmp_path)
    save(client)
    project = decide(client, queue(client)[0], reopenRally=True).json()["project"]
    rally_one(project)["winner"] = "home" if rally_one(project)["winner"] == "away" else "away"
    project = client.put("/api/project", json=project).json()
    after = client.post("/api/proposals/undo", json={"setId": "set-1", "revision": project["revision"]}).json()["project"]
    assert not rally_one(after)["confirmed"]
    assert not any(c.get("proposalId") for c in rally_one(after)["contacts"])


def test_undo_unconfirms_a_rally_that_was_reconfirmed_with_the_contact(tmp_path):
    _, client = make(tmp_path)
    save(client)
    project = decide(client, queue(client)[0], reopenRally=True).json()["project"]
    rally_one(project)["winner"] = "home" if rally_one(project)["winner"] == "away" else "away"
    rally_one(project)["confirmed"] = True
    project = client.put("/api/project", json=project).json()
    after = client.post("/api/proposals/undo", json={"setId": "set-1", "revision": project["revision"]}).json()["project"]
    assert not any(c.get("proposalId") for c in rally_one(after)["contacts"])
    assert not rally_one(after)["confirmed"]


def test_stale_revision_and_failed_write_change_neither_side(tmp_path, monkeypatch):
    store, client = make(tmp_path)
    before = client.get("/api/project").json()
    save(client)
    item = queue(client)[0]
    stale = client.post(f"/api/proposals/{item['id']}/decide",
                        json={"decision": "accept", "revision": before["revision"] - 1, "reopenRally": True})
    assert stale.status_code == 409
    assert stale.json() == {"detail": "stale revision", "revision": before["revision"]}

    def boom(*_args):
        raise RuntimeError("disk full")

    monkeypatch.setattr("server.proposals._mark", boom)
    broken = TestClient(create_app(store), raise_server_exceptions=False)
    response = broken.post(f"/api/proposals/{item['id']}/decide",
                           json={"decision": "accept", "revision": before["revision"], "reopenRally": True})
    assert response.status_code == 500
    assert client.get("/api/project").json() == before
    assert queue(client)[0]["status"] == "open"


def test_edit_to_opponent_or_unknown_player_and_bad_player(tmp_path):
    _, client = make(tmp_path)
    save(client, times=(3.0, 4.0))
    first, second = queue(client)
    bad = decide(client, first, playerId="nobody", reopenRally=True)
    assert bad.status_code == 400
    opponent = decide(client, first, team="away", playerId=None, reopenRally=True).json()
    assert opponent["status"] == "edited"
    unknown = decide(client, second, playerId=None, skill="block").json()
    assert unknown["status"] == "edited"
    added = [c for c in rally_one(unknown["project"])["contacts"] if c.get("proposalId")]
    assert sorted((c["team"], c["playerId"] or "", c["skill"]) for c in added) == [
        ("away", "", "attack"), ("home", "", "block"),
    ]
    assert decide(client, first).status_code == 409


def test_time_outside_every_rally_stays_open_with_a_reason(tmp_path):
    _, client = make(tmp_path)
    save(client, times=(6.5,))
    item = queue(client)[0]
    assert item["rallyId"] is None and "no rally" in item["note"]
    assert decide(client, item).status_code == 409
    assert queue(client)[0]["status"] == "open"


def test_disagreements_sort_first_then_low_confidence(tmp_path):
    _, client = make(tmp_path)
    project = client.get("/api/project").json()
    number = project["home"]["players"][0]["number"]
    calm = fixture(project, (6.5,))
    calm["events"][0]["ball"] = [100, 150]
    noisy = fixture(project, (50.0,), jerseys=[number, "99"])
    noisy["frames"][1]["detections"][0]["jerseyConfidence"] = 0.4
    for body in (calm, noisy):
        client.post("/api/proposals", json={"setId": "set-1", "side": "home", "fixture": body})
    first, second = queue(client)
    assert first["proposed"]["time"] == 50.0
    assert first["confidence"] > second["confidence"]
    assert "jersey" in [d["kind"] for d in first["disagreements"]]


def test_metrics_count_decisions_and_missed_contacts(tmp_path):
    _, client = make(tmp_path)
    assert client.get("/api/proposals/metrics").json()["rows"] == []
    save(client, camera="end line")
    row = client.get("/api/proposals/metrics").json()["rows"]
    attack = next(r for r in row if r["skill"] == "attack")
    assert (attack["camera"], attack["offered"], attack["precision"], attack["medianSeconds"]) == ("end line", 1, None, None)
    assert attack["verdict"] == "not enough reviewed suggestions"
    decide(client, queue(client)[0], reopenRally=True, seconds=6)
    rows = client.get("/api/proposals/metrics").json()["rows"]
    attack = next(r for r in rows if r["skill"] == "attack")
    assert (attack["accepted"], attack["precision"], attack["medianSeconds"]) == (1, 1.0, 6)

    project = client.get("/api/project").json()
    rally_one(project)["contacts"].append({
        "id": "late-dig", "time": 3.05, "team": "home", "playerId": None, "skill": "dig",
        "outcome": "dig", "grade": "", "phase": "", "origin": None, "end": None, "nextId": None,
    })
    client.put("/api/project", json=project)
    rows = client.get("/api/proposals/metrics").json()["rows"]
    assert next(r for r in rows if r["skill"] == "dig")["missed"] == 1


def test_player_is_denied_and_clubs_do_not_share_suggestions(tmp_path):
    _, client = make(tmp_path)
    client.post("/api/club/setup", json={"clubName": "Harbor", "name": "Alex", "password": "password1"}, headers=ORIGIN)
    save_body = {"setId": "set-1", "side": "home", "fixture": fixture(client.get("/api/project").json())}
    assert client.post("/api/proposals", json=save_body, headers=ORIGIN).status_code == 200
    item = queue(client)[0]
    client.post("/api/members", json={"name": "Pat", "password": "password2", "role": "player"}, headers=ORIGIN)
    club_id = client.get("/api/session").json()["club"]["id"]
    player = TestClient(client.app)
    assert player.post("/api/login", json={"clubId": club_id, "name": "Pat", "password": "password2"}, headers=ORIGIN).cookies.get(COOKIE_NAME)
    assert player.get("/api/proposals").status_code == 403
    assert player.get("/api/proposals/metrics").status_code == 403
    assert player.post("/api/proposals", json=save_body, headers=ORIGIN).status_code == 403
    assert player.post(f"/api/proposals/{item['id']}/decide", json={"decision": "reject"}, headers=ORIGIN).status_code == 403
    assert player.post("/api/proposals/undo", json={"setId": "set-1"}, headers=ORIGIN).status_code == 403

    other = client.post("/api/clubs", json={"clubName": "Ridge", "name": "Sam", "password": "password3"}, headers=ORIGIN).json()
    sam = TestClient(client.app)
    sam.post("/api/login", json={"clubId": other["id"], "name": "Sam", "password": "password3"}, headers=ORIGIN)
    assert sam.get("/api/proposals").json()["proposals"] == []
    assert sam.post(f"/api/proposals/{item['id']}/decide", json={"decision": "reject"}, headers=ORIGIN).status_code == 404


def test_backup_restores_suggestions_and_older_backups_still_restore(tmp_path):
    store, client = make(tmp_path / "a")
    save(client)
    decide(client, queue(client)[0], reopenRally=True)
    archive = tmp_path / "backup.zip"
    write_backup_zip(archive, store, include_media=False)

    other, other_client = make(tmp_path / "b")
    restore_backup(other, archive, other.get_project()["revision"])
    assert [item["status"] for item in queue(other_client)] == ["accepted"]
    assert queue(other_client)[0]["contactMissing"] is False

    old = tmp_path / "old.zip"
    with zipfile.ZipFile(archive) as source, zipfile.ZipFile(old, "w") as target:
        for name in source.namelist():
            data = source.read(name)
            if name.endswith("proposals.json"):
                continue
            if name.endswith("manifest.json"):
                manifest = json.loads(data)
                manifest["checksums"].pop("proposals.json")
                data = json.dumps(manifest).encode()
            target.writestr(name, data)
    assert read_backup_zip(old)["proposals"] is None
    restore_backup(other, old, other.get_project()["revision"])
    assert len(queue(other_client)) == 1


def test_suggestion_padding_defaults_to_none_and_is_bounded(tmp_path):
    store, client = make(tmp_path)
    video = client.get("/api/project").json()["sets"][0]["videoId"]
    proposal = json.dumps({"intervals": [{"start": 2.0, "end": 3.0}]}).encode()

    def run(**data):
        return client.post("/api/suggestions", data={"videoId": video, **data},
                           files={"file": ("proposal.json", proposal, "application/json")})

    plain = run().json()["intervals"][0]
    padded = run(padding="0.2").json()["intervals"][0]
    assert padded["start"] == plain["start"] - 0.2 and padded["end"] == plain["end"] + 0.2
    assert run(padding="-1").status_code == 400
    assert run(padding="nan").status_code == 400


def test_a_contact_tagged_after_its_suggestion_was_rejected_counts_as_missed(tmp_path):
    _, client = make(tmp_path)
    save(client)

    def missed():
        rows = client.get("/api/proposals/metrics").json()["rows"]
        return next((row["missed"] for row in rows if row["skill"] == "attack"), 0)

    project = client.get("/api/project").json()
    rally_one(project)["contacts"].append({
        "id": "by-hand", "time": 3.05, "team": "home", "playerId": None, "skill": "attack",
        "outcome": "play", "grade": "", "phase": "", "origin": None, "end": None, "nextId": None,
    })
    client.put("/api/project", json=project)
    open_missed = missed()
    assert decide(client, queue(client)[0], "reject").status_code == 200
    assert missed() == open_missed + 1
