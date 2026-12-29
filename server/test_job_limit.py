"""One member cannot fill the job queue."""

from fastapi.testclient import TestClient

from server.jobs import MAX_WAITING
from server.main import create_app
from server.store import Store
from server.vision_bridge import process_sample_dir

ORIGIN = {"Origin": "http://testserver"}


def make(tmp_path):
    client = TestClient(create_app(Store(tmp_path / "data", sample_dir=process_sample_dir())))
    client.app.state.jobs.autostart = False
    return client


def queue(client, number, **extra):
    body = {"kind": "reel", "setId": "set-1", "sources": [{"rallyId": "r1"}], "before": number / 10, **extra}
    return client.post("/api/jobs", json=body, headers=ORIGIN)


def test_a_member_has_a_limit_of_waiting_jobs(tmp_path):
    client = make(tmp_path)
    client.post("/api/club/setup", json={"clubName": "Harbor", "name": "Alex", "password": "password1"}, headers=ORIGIN)
    client.patch("/api/policy", json={"playerExport": True}, headers=ORIGIN)
    client.post("/api/members", json={"name": "Pat", "password": "password2", "role": "player"}, headers=ORIGIN)
    club_id = client.get("/api/session").json()["club"]["id"]
    player = TestClient(client.app)
    player.post("/api/login", json={"clubId": club_id, "name": "Pat", "password": "password2"}, headers=ORIGIN)

    jobs = [queue(player, number) for number in range(MAX_WAITING)]
    assert [job.status_code for job in jobs] == [200] * MAX_WAITING
    refused = queue(player, MAX_WAITING)
    assert refused.status_code == 429
    assert "waiting" in refused.json()["detail"]
    # Asking again for a waiting job adds nothing, so it is still answered.
    assert queue(player, 0).json()["reused"] is True
    assert queue(client, MAX_WAITING).status_code == 200
    player.post(f"/api/jobs/{jobs[0].json()['id']}/cancel", headers=ORIGIN)
    assert queue(player, MAX_WAITING).status_code == 200


def test_local_mode_has_no_limit(tmp_path):
    client = make(tmp_path)
    for number in range(8):
        assert queue(client, number).status_code == 200
