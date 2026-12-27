from pathlib import Path

from fastapi.testclient import TestClient

from server.auth import COOKIE_NAME
from server.main import create_app
from server.store import Store
from server.vision_bridge import process_sample_dir

ORIGIN = {"Origin": "http://testserver"}


def make_store(tmp_path: Path) -> Store:
    return Store(tmp_path / "data", sample_dir=process_sample_dir())


def make_client(tmp_path: Path) -> TestClient:
    return TestClient(create_app(make_store(tmp_path)))


def setup_club(client: TestClient, club_name: str = "Harbor", name: str = "Alex") -> dict:
    response = client.post(
        "/api/club/setup",
        json={"clubName": club_name, "name": name, "password": "password1"},
        headers=ORIGIN,
    )
    assert response.status_code == 200, response.text
    cookie = response.cookies.get(COOKIE_NAME)
    assert cookie
    set_cookie = response.headers.get("set-cookie", "")
    assert "HttpOnly" in set_cookie
    assert "behind6_session" in set_cookie
    return response.json()


def login(client: TestClient, club_id: str, name: str, password: str) -> TestClient:
    other = TestClient(client.app)
    response = other.post(
        "/api/login",
        json={"clubId": club_id, "name": name, "password": password},
        headers=ORIGIN,
    )
    assert response.status_code == 200, response.text
    return other


def test_local_session_keeps_open_sample_and_full_rights(tmp_path):
    client = make_client(tmp_path)
    session = client.get("/api/session").json()
    assert session["mode"] == "local"
    assert session["user"] is None
    assert session["club"] is None
    assert session["owner"] is True
    assert session["policy"]["ballDetection"] is True
    assert session["policy"]["playerExport"] is True
    project = client.get("/api/project")
    assert project.status_code == 200
    assert project.json()["revision"] == 1
    clubs = client.get("/api/clubs").json()
    assert clubs == {"clubs": []}


def test_setup_preserves_project_and_blocks_anonymous_reads(tmp_path):
    client = make_client(tmp_path)
    project = client.get("/api/project").json()
    project["name"] = "Harbor film"
    saved = client.put("/api/project", json=project)
    assert saved.status_code == 200
    session = setup_club(client)
    assert session["mode"] == "club"
    assert session["user"]["name"] == "Alex"
    assert session["user"]["role"] == "admin"
    assert session["owner"] is True
    assert session["club"]["name"] == "Harbor"
    assert session["policy"]["playerUpload"] is False
    kept = client.get("/api/project").json()
    assert kept["name"] == "Harbor film"
    assert kept["revision"] == saved.json()["revision"]
    anonymous = TestClient(client.app)
    denied = anonymous.get("/api/project")
    assert denied.status_code == 401
    logged_out = anonymous.get("/api/session").json()
    assert logged_out["mode"] == "club"
    assert logged_out["user"] is None
    video_id = kept["sets"][0]["videoId"]
    video = anonymous.get(f"/api/video/{video_id}")
    assert video.status_code == 401
    again = client.post(
        "/api/club/setup",
        json={"clubName": "Other", "name": "Blair", "password": "password2"},
        headers=ORIGIN,
    )
    assert again.status_code == 409


def test_two_clubs_cannot_read_each_others_project_or_film(tmp_path):
    owner = make_client(tmp_path)
    setup_club(owner)
    harbor = owner.get("/api/project").json()
    harbor["name"] = "Harbor only"
    assert owner.put("/api/project", json=harbor, headers=ORIGIN).status_code == 200
    harbor_video = harbor["sets"][0]["videoId"]
    created = owner.post(
        "/api/clubs",
        json={"clubName": "Lakeside", "name": "Blair", "password": "password2"},
        headers=ORIGIN,
    )
    assert created.status_code == 200
    lakeside_id = created.json()["id"]
    lakeside = login(owner, lakeside_id, "Blair", "password2")
    other = lakeside.get("/api/project").json()
    assert other["name"] != "Harbor only"
    other["name"] = "Lakeside only"
    assert lakeside.put("/api/project", json=other, headers=ORIGIN).status_code == 200
    assert owner.get("/api/project").json()["name"] == "Harbor only"
    stolen = lakeside.get(f"/api/video/{harbor_video}")
    assert stolen.status_code == 404
    report = lakeside.get("/api/match-report")
    assert report.status_code == 200
    history = owner.get("/api/history").json()["revisions"]
    assert history


def test_roles_playlists_corrections_and_player_policy(tmp_path):
    admin = make_client(tmp_path)
    session = setup_club(admin)
    club_id = session["club"]["id"]
    coach = admin.post(
        "/api/members",
        json={"name": "Riley", "password": "password3", "role": "coach"},
        headers=ORIGIN,
    )
    player = admin.post(
        "/api/members",
        json={"name": "Sam", "password": "password4", "role": "player"},
        headers=ORIGIN,
    )
    assert coach.status_code == 200
    assert player.status_code == 200
    assert player.json()["owner"] is False
    coach_client = login(admin, club_id, "Riley", "password3")
    player_client = login(admin, club_id, "Sam", "password4")
    project = coach_client.get("/api/project").json()
    project["name"] = "Coach edit"
    saved = coach_client.put("/api/project", json=project, headers=ORIGIN)
    assert saved.status_code == 200
    blocked = player_client.put("/api/project", json=saved.json(), headers=ORIGIN)
    assert blocked.status_code == 403
    visible = player_client.get("/api/project").json()
    assert visible["name"] == "Coach edit"
    report = player_client.get("/api/report", params={"setId": "set-1"})
    assert report.status_code == 200
    video_id = visible["sets"][0]["videoId"]
    playlist = player_client.post(
        "/api/playlists",
        json={
            "name": "My digs",
            "videoId": video_id,
            "intervals": [{"id": "r1", "start": 2.0, "end": 5.4}],
            "before": 1,
            "after": 1,
        },
        headers=ORIGIN,
    )
    assert playlist.status_code == 200
    listed = player_client.get("/api/playlists").json()["playlists"]
    assert listed[0]["name"] == "My digs"
    hidden = coach_client.get(f"/api/playlists/{playlist.json()['id']}")
    assert hidden.status_code == 404
    correction = player_client.post(
        "/api/corrections",
        json={"rallyId": "r1", "note": "Block touch", "patch": {"skill": "block"}},
        headers=ORIGIN,
    )
    assert correction.status_code == 200
    player_rows = player_client.get("/api/corrections").json()["corrections"]
    coach_rows = coach_client.get("/api/corrections").json()["corrections"]
    assert len(player_rows) == 1
    assert len(coach_rows) == 1
    accepted = coach_client.patch(
        f"/api/corrections/{correction.json()['id']}",
        json={"status": "accepted"},
        headers=ORIGIN,
    )
    assert accepted.status_code == 200
    assert accepted.json()["status"] == "accepted"
    still = player_client.get("/api/project").json()
    assert still["revision"] == saved.json()["revision"]
    upload = player_client.post(
        "/api/video",
        files={"file": ("clip.mp4", b"not-a-video", "video/mp4")},
        headers=ORIGIN,
    )
    assert upload.status_code == 403
    export = player_client.post(
        "/api/reel",
        json={"videoId": video_id, "intervals": [{"id": "r1", "start": 2.0, "end": 5.4}], "before": 0, "after": 0},
        headers=ORIGIN,
    )
    assert export.status_code == 403
    csv_denied = player_client.get("/api/export.csv")
    assert csv_denied.status_code == 403
    enabled = admin.patch(
        "/api/policy",
        json={"playerUpload": True, "playerExport": True},
        headers=ORIGIN,
    )
    assert enabled.status_code == 200
    csv_ok = player_client.get("/api/export.csv")
    assert csv_ok.status_code == 200
    assert "text/csv" in csv_ok.headers.get("content-type", "")


def test_revocation_blocks_project_and_video_download(tmp_path):
    admin = make_client(tmp_path)
    session = setup_club(admin)
    created = admin.post(
        "/api/members",
        json={"name": "Sam", "password": "password4", "role": "player"},
        headers=ORIGIN,
    )
    member_id = created.json()["id"]
    player = login(admin, session["club"]["id"], "Sam", "password4")
    project = player.get("/api/project").json()
    video_id = project["sets"][0]["videoId"]
    assert player.get(f"/api/video/{video_id}").status_code == 200
    revoked = admin.patch(
        f"/api/members/{member_id}",
        json={"revoked": True},
        headers=ORIGIN,
    )
    assert revoked.status_code == 200
    assert player.get("/api/project").status_code == 401
    assert player.get(f"/api/video/{video_id}").status_code == 401
    ranged = player.get(f"/api/video/{video_id}", headers={"Range": "bytes=0-15"})
    assert ranged.status_code == 401
    again = TestClient(admin.app).post(
        "/api/login",
        json={"clubId": session["club"]["id"], "name": "Sam", "password": "password4"},
        headers=ORIGIN,
    )
    assert again.status_code == 401


def test_owner_transfer_and_admin_cannot_revoke_owner(tmp_path):
    admin = make_client(tmp_path)
    session = setup_club(admin)
    coach = admin.post(
        "/api/members",
        json={"name": "Riley", "password": "password3", "role": "coach"},
        headers=ORIGIN,
    ).json()
    owner_id = session["user"]["id"]
    blocked = admin.patch(
        f"/api/members/{owner_id}",
        json={"revoked": True},
        headers=ORIGIN,
    )
    assert blocked.status_code == 400
    transferred = admin.post(
        "/api/club/transfer",
        json={"memberId": coach["id"]},
        headers=ORIGIN,
    )
    assert transferred.status_code == 200
    assert transferred.json()["owner"] is False
    riley = login(admin, session["club"]["id"], "Riley", "password3")
    riley_session = riley.get("/api/session").json()
    assert riley_session["owner"] is True
    assert riley_session["user"]["role"] == "admin"
    members = riley.get("/api/members").json()["members"]
    owners = [item for item in members if item["owner"]]
    assert len(owners) == 1
    assert owners[0]["id"] == coach["id"]
    leftover = admin.post(
        "/api/club/transfer",
        json={"memberId": owner_id},
        headers=ORIGIN,
    )
    assert leftover.status_code == 403


def test_policy_switches_block_detection_and_keep_manual_review(tmp_path):
    admin = make_client(tmp_path)
    setup_club(admin)
    project = admin.get("/api/project").json()
    video_id = project["sets"][0]["videoId"]
    disabled = admin.patch(
        "/api/policy",
        json={"ballDetection": False, "rallySuggestions": False},
        headers=ORIGIN,
    )
    assert disabled.status_code == 200
    detect = admin.post("/api/suggestions", data={"videoId": video_id}, headers=ORIGIN)
    assert detect.status_code == 403
    project["name"] = "Manual review"
    saved = admin.put("/api/project", json=project, headers=ORIGIN)
    assert saved.status_code == 200
    report = admin.get("/api/match-report", params={"rotation": 4})
    assert report.status_code == 200
    assert report.json()["stats"]["rotationRows"]
    calibrate = admin.post(
        "/api/calibrate",
        json={"corners": [[50, 475], [910, 475], [700, 130], [260, 130]], "point": [50, 475]},
        headers=ORIGIN,
    )
    assert calibrate.status_code == 200
    import_only = admin.patch(
        "/api/policy",
        json={"ballDetection": False, "rallySuggestions": True},
        headers=ORIGIN,
    )
    assert import_only.status_code == 200
    still_detect = admin.post("/api/suggestions", data={"videoId": video_id}, headers=ORIGIN)
    assert still_detect.status_code == 403
    manifest = tmp_path / "proposal.json"
    manifest.write_text('{"intervals": [{"start": 2.0, "end": 5.4}]}')
    with manifest.open("rb") as handle:
        imported = admin.post(
            "/api/suggestions",
            data={"videoId": video_id},
            files={"file": ("manifest.json", handle, "application/json")},
            headers=ORIGIN,
        )
    assert imported.status_code == 200
    assert imported.json()["intervals"][0]["start"] == 2.0
    player = admin.post(
        "/api/members",
        json={"name": "Sam", "password": "password4", "role": "player"},
        headers=ORIGIN,
    )
    assert player.status_code == 200
    denied = admin.patch("/api/policy", json={"paidModels": True}, headers=ORIGIN)
    assert denied.status_code == 400


def test_club_mode_survives_restart_and_cross_origin_writes_fail(tmp_path):
    data = tmp_path / "data"
    client = TestClient(create_app(Store(data, sample_dir=process_sample_dir())))
    setup_club(client)
    project = client.get("/api/project").json()
    project["name"] = "Restart club"
    saved = client.put("/api/project", json=project, headers=ORIGIN)
    assert saved.status_code == 200
    cookie = client.cookies.get(COOKIE_NAME)
    blocked = client.put(
        "/api/project",
        json=saved.json(),
        headers={"Origin": "http://evil.example"},
    )
    assert blocked.status_code == 403
    restarted = TestClient(
        create_app(Store(data, sample_dir=process_sample_dir(), seed_sample=False))
    )
    session = restarted.get("/api/session").json()
    assert session["mode"] == "club"
    assert session["user"] is None
    restarted.cookies.set(COOKIE_NAME, cookie)
    again = restarted.get("/api/project").json()
    assert again["name"] == "Restart club"
    clubs = restarted.get("/api/clubs").json()["clubs"]
    assert clubs[0]["name"] == "Harbor"
    login_ok = restarted.post(
        "/api/login",
        json={"clubId": clubs[0]["id"], "name": "Alex", "password": "password1"},
        headers=ORIGIN,
    )
    assert login_ok.status_code == 200
    backup = restarted.get("/api/backup")
    assert backup.status_code == 200
    members_before = restarted.get("/api/members").json()["members"]
    restored = restarted.post(
        "/api/restore",
        data={"revision": str(again["revision"])},
        files={"file": ("behind6-backup.zip", backup.content, "application/zip")},
        headers=ORIGIN,
    )
    assert restored.status_code == 200
    members_after = restarted.get("/api/members").json()["members"]
    assert members_after == members_before
    policy = restarted.get("/api/session").json()["policy"]
    assert policy["playerUpload"] is False
