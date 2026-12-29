"""A user can start the server twice on the same data folder."""

import subprocess
import sys
import time
from pathlib import Path

from fastapi.testclient import TestClient

from server.main import create_app
from server.store import Store
from server.vision_bridge import process_sample_dir

ROUNDS = 25
ROOT = Path(__file__).resolve().parent.parent

# Each process is a whole app on the same folder. It waits for the go file so both work at once.
SERVER = """
import sys, time
from pathlib import Path
from fastapi.testclient import TestClient
from server import vision_bridge
from server.main import create_app
from server.store import Store

data, sample, name, task, rounds = sys.argv[1:]
client = TestClient(create_app(Store(Path(data), sample_dir=Path(sample))))
client.app.state.jobs.autostart = False
project = client.get("/api/project").json()
Path(data, "ready-" + name).touch()
while not Path(data, "go").exists():
    time.sleep(0.01)
if task == "season":
    for number in range(int(rounds)):
        key = f"{name}-{number}"
        body = {"imports": [{"project": {**project, "name": key}, "matchKey": key}]}
        response = client.post("/api/season/import", json=body)
        assert response.status_code == 200, response.text
elif task == "jobs":
    def render(source, output, intervals, before, after, progress=None):
        with open(Path(data, "renders"), "a") as log:
            log.write(f"{before}\\n")
        time.sleep(0.02)
        output.write_bytes(b"film")
        return {"clips": [], "rallyIds": []}

    vision_bridge.render = render
    while client.app.state.jobs.run_once():
        pass
else:
    saved = 0
    while saved < int(rounds):
        current = client.get("/api/project").json()
        current["name"] = current["name"] + name
        response = client.put("/api/project", json=current)
        assert response.status_code in (200, 409), response.text
        saved += response.status_code == 200
"""


def run_both(data: Path, task: str, rounds: int = ROUNDS) -> None:
    processes = [
        subprocess.Popen(
            [sys.executable, "-c", SERVER, str(data), str(process_sample_dir()), name, task, str(rounds)],
            cwd=ROOT, stderr=subprocess.PIPE, text=True,
        )
        for name in ("A", "B")
    ]
    deadline = time.monotonic() + 60
    while not all((data / f"ready-{name}").exists() for name in ("A", "B")):
        assert time.monotonic() < deadline and all(item.poll() is None for item in processes)
        time.sleep(0.02)
    (data / "go").touch()
    for process in processes:
        _, errors = process.communicate(timeout=120)
        assert process.returncode == 0, errors


def make(tmp_path):
    client = TestClient(create_app(Store(tmp_path / "data", sample_dir=process_sample_dir())))
    client.app.state.jobs.autostart = False
    return client, tmp_path / "data"


def test_season_imports_from_both_are_kept(tmp_path):
    client, data = make(tmp_path)
    run_both(data, "season")
    assert client.get("/api/season").json()["matchCount"] == 2 * ROUNDS


def test_project_saves_from_both_are_kept(tmp_path):
    client, data = make(tmp_path)
    before = client.get("/api/project").json()
    run_both(data, "save", 10)
    after = client.get("/api/project").json()
    assert after["revision"] == before["revision"] + 20
    assert sorted(after["name"][len(before["name"]):]) == ["A"] * 10 + ["B"] * 10


def test_each_job_runs_once(tmp_path):
    client, data = make(tmp_path)
    for number in range(12):
        body = {"kind": "reel", "setId": "set-1", "sources": [{"rallyId": "r1"}], "before": number / 10}
        assert client.post("/api/jobs", json=body).status_code == 200
    run_both(data, "jobs")
    renders = (data / "renders").read_text().split()
    assert sorted(renders) == sorted(str(number / 10) for number in range(12))
    assert {job["status"] for job in client.get("/api/jobs").json()["jobs"]} == {"done"}
