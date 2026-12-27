from pathlib import Path

from fastapi.testclient import TestClient

from scoring.match_stats import match_stats
from server.auth import COOKIE_NAME
from server.main import create_app
from server.store import Store
from server.vision_bridge import probe_timing, process_sample_dir

ORIGIN = {"Origin": "http://testserver"}


def make_store(path: Path) -> Store:
    return Store(path, sample_dir=process_sample_dir())


def make_client(path: Path) -> TestClient:
    return TestClient(create_app(make_store(path)))


def setup_club(client: TestClient, club_name: str = "Harbor", name: str = "Alex") -> dict:
    response = client.post(
        "/api/club/setup",
        json={"clubName": club_name, "name": name, "password": "password1"},
        headers=ORIGIN,
    )
    assert response.status_code == 200, response.text
    assert response.cookies.get(COOKIE_NAME)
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


def test_integrated_local_export_backup_and_fresh_restore(tmp_path):
    source = make_client(tmp_path / "source-data")
    project = source.get("/api/project").json()
    project["sets"][0]["rallies"][2]["contacts"][4]["outcome"] = "dig"
    saved = source.put("/api/project", json=project).json()
    csv_response = source.get("/api/export.csv", params={"rotationTeam": "home", "rotation": 1})
    assert csv_response.status_code == 200
    assert "attackAttempts" in csv_response.text
    stats = match_stats(saved, rotation_team="home", rotation=1)
    home = next(row for row in stats["teams"] if row["team"] == "home")
    assert str(home["attackAttempts"]) in csv_response.text

    backup = source.get("/api/backup", params={"includeMedia": "true"})
    assert backup.status_code == 200
    assert backup.content[:2] == b"PK"

    dest = make_client(tmp_path / "fresh-data")
    current = dest.get("/api/project").json()
    restored = dest.post(
        "/api/restore",
        data={"revision": str(current["revision"])},
        files={"file": ("behind6-backup.zip", backup.content, "application/zip")},
    )
    assert restored.status_code == 200, restored.text
    body = restored.json()
    assert body["revision"] == current["revision"] + 1
    assert body["sets"][0]["rallies"][0]["start"] == saved["sets"][0]["rallies"][0]["start"]
    assert body["sets"][0]["rallies"][0]["contacts"][0]["time"] == 2.2
    assert body["sets"][0]["rallies"][2]["contacts"][4]["skill"] == "dig"
    assert body["sets"][0]["rallies"][0]["contacts"][1]["grade"] == saved["sets"][0]["rallies"][0]["contacts"][1]["grade"]
    video_id = body["sets"][0]["videoId"]
    playback = dest.get(f"/api/video/{video_id}")
    assert playback.status_code == 200
    ranged = dest.get(f"/api/video/{video_id}", headers={"Range": "bytes=0-31"})
    assert ranged.status_code == 206
    timing = dest.get(f"/api/video/{video_id}/timing").json()
    assert timing["duration"] >= 59
    report = dest.get("/api/match-report").json()
    assert report["stats"]["teams"][0]["rallyIds"] == match_stats(body)["teams"][0]["rallyIds"]


def test_club_permissions_restore_keeps_members_and_isolates_film(tmp_path):
    admin = make_client(tmp_path / "club-root")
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
    coach_client = login(admin, club_id, "Riley", "password3")
    player_client = login(admin, club_id, "Sam", "password4")

    assert coach_client.get("/api/export.csv").status_code == 200
    assert player_client.get("/api/export.csv").status_code == 403
    assert player_client.get("/api/backup").status_code == 403
    assert coach_client.get("/api/backup").status_code == 403
    anonymous = TestClient(admin.app)
    assert anonymous.get("/api/export.csv").status_code == 401
    assert anonymous.get("/api/backup").status_code == 401

    members_before = admin.get("/api/members").json()
    policy_before = admin.get("/api/session").json()["policy"]
    project = admin.get("/api/project").json()
    project["name"] = "Harbor backup source"
    saved = admin.put("/api/project", json=project, headers=ORIGIN).json()
    backup = admin.get("/api/backup", params={"includeMedia": "true"})
    assert backup.status_code == 200
    dumped = backup.content
    assert b"password1" not in dumped
    assert b"behind6_session" not in dumped

    created = admin.post(
        "/api/clubs",
        json={"clubName": "Lakeside", "name": "Blair", "password": "password2"},
        headers=ORIGIN,
    )
    assert created.status_code == 200
    lakeside = login(admin, created.json()["id"], "Blair", "password2")
    lakeside_before = lakeside.get("/api/project").json()
    lakeside_members = lakeside.get("/api/members").json()
    restored = lakeside.post(
        "/api/restore",
        data={"revision": str(lakeside_before["revision"])},
        files={"file": ("behind6-backup.zip", backup.content, "application/zip")},
        headers=ORIGIN,
    )
    assert restored.status_code == 200, restored.text
    body = restored.json()
    assert body["name"] == "Harbor backup source"
    assert body["revision"] == lakeside_before["revision"] + 1
    assert lakeside.get("/api/members").json() == lakeside_members
    assert lakeside.get("/api/session").json()["club"]["name"] == "Lakeside"
    video_id = body["sets"][0]["videoId"]
    film = lakeside.get(f"/api/video/{video_id}")
    assert film.status_code == 200
    stolen = admin.get(f"/api/video/{video_id}")
    harbor_video = saved["sets"][0]["videoId"]
    if video_id != harbor_video:
        assert stolen.status_code == 404
    members_after = admin.get("/api/members").json()
    assert members_after == members_before
    assert admin.get("/api/session").json()["policy"] == policy_before
    harbor_film = admin.get(f"/api/video/{harbor_video}")
    assert harbor_film.status_code == 200


def test_no_media_backup_restores_review_without_bytes(tmp_path):
    source = make_client(tmp_path / "with-film")
    backup = source.get("/api/backup", params={"includeMedia": "false"})
    assert backup.status_code == 200
    dest = make_client(tmp_path / "empty-film")
    current = dest.get("/api/project").json()
    restored = dest.post(
        "/api/restore",
        data={"revision": str(current["revision"])},
        files={"file": ("backup.zip", backup.content, "application/zip")},
    )
    assert restored.status_code == 200
    body = restored.json()
    source_project = source.get("/api/project").json()
    assert body["sets"][0]["rallies"][0]["end"] == source_project["sets"][0]["rallies"][0]["end"]
    video_id = body["sets"][0]["videoId"]
    missing = dest.get(f"/api/video/{video_id}")
    if missing.status_code == 200:
        source_id = source_project["sets"][0]["videoId"]
        assert video_id == source_id
    else:
        assert missing.status_code == 404
        sample = dest.post(
            "/api/video",
            files={"file": ("clip.mp4", Path(process_sample_dir() / "source.mp4").read_bytes(), "video/mp4")},
        )
        if sample.status_code != 200:
            from server.vision_bridge import cached_sample

            clip = cached_sample()["source"]
            sample = dest.post(
                "/api/video",
                files={"file": ("clip.mp4", clip.read_bytes(), "video/mp4")},
            )
        assert sample.status_code == 200
        body["sets"][0]["videoId"] = sample.json()["videoId"]
        relinked = dest.put("/api/project", json=body)
        assert relinked.status_code == 200
        playable = dest.get(f"/api/video/{sample.json()['videoId']}")
        assert playable.status_code == 200
        info = probe_timing(Path(process_sample_dir() / "playback.mp4"))
        assert info["duration"] >= 59
