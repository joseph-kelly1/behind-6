"""A field of the wrong JSON type is a client error, never a server error."""

import pytest

from server.test_proposals import decide, fixture, make, queue, save

WRONG = [[], {}, ["home"], {"a": 1}]


@pytest.mark.parametrize("field", ["team", "skill", "playerId"])
def test_a_decision_with_a_field_of_the_wrong_type_is_refused(tmp_path, field):
    _, client = make(tmp_path)
    save(client)
    item = queue(client)[0]
    for value in WRONG:
        response = decide(client, item, reopenRally=True, **{field: value})
        assert response.status_code == 400, (field, value, response.text)


def test_saving_suggestions_with_a_side_of_the_wrong_type_is_refused(tmp_path):
    _, client = make(tmp_path)
    save(client)
    project = client.get("/api/project").json()
    for value in WRONG:
        body = {"setId": "set-1", "side": value, "fixture": fixture(project)}
        assert client.post("/api/proposals", json=body).status_code == 400, value


def test_numbers_too_large_to_use_are_refused(tmp_path):
    _, client = make(tmp_path)
    save(client)
    huge = 10**400
    project = client.get("/api/project").json()
    offset = {"setId": "set-1", "side": "home", "fixture": fixture(project), "offset": huge}
    assert client.post("/api/proposals", json=offset).status_code == 400
    item = queue(client)[0]
    assert decide(client, item, reopenRally=True, time=huge).status_code == 400
    assert decide(client, item, reopenRally=True, seconds=huge).status_code == 400
    reel = {"kind": "reel", "setId": "set-1", "sources": [{"rallyId": "r1"}], "before": huge}
    assert client.post("/api/jobs", json=reel).status_code == 400


def test_a_reel_name_that_cannot_be_sent_back_is_refused(tmp_path):
    _, client = make(tmp_path)
    client.app.state.jobs.autostart = False
    body = b'{"kind": "reel", "setId": "set-1", "sources": [{"rallyId": "r1"}], "name": "\\ud800"}'
    response = client.post("/api/jobs", content=body, headers={"Content-Type": "application/json"})
    assert response.status_code == 400
    assert client.get("/api/jobs").status_code == 200
