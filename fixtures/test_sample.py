from fixtures.sample import sample_project

WINDOWS = [
    (2.0, 5.4),
    (8.0, 11.4),
    (14.0, 17.4),
    (20.0, 23.4),
    (26.0, 29.4),
    (32.0, 35.4),
    (38.0, 41.4),
    (44.0, 47.4),
    (50.0, 53.4),
    (56.0, 59.4),
]


def test_sample_has_two_rosters_opposite_sets_and_ten_points():
    project = sample_project({"set-1": "vid_sample", "set-2": "vid_sample"})
    assert len(project["home"]["players"]) >= 6
    assert len(project["away"]["players"]) >= 6
    assert project["sets"][0]["near"] != project["sets"][1]["near"]
    rallies = project["sets"][0]["rallies"]
    assert len(rallies) == 10
    for rally, window in zip(rallies, WINDOWS):
        assert (rally["start"], rally["end"]) == window
        for contact in rally["contacts"]:
            assert window[0] <= contact["time"] <= window[1]
    skills = {contact["skill"] for rally in rallies for contact in rally["contacts"]}
    players = {contact["playerId"] for rally in rallies for contact in rally["contacts"]}
    assert "block" in skills and "dig" in skills
    assert None in players
    assert any(contact["skill"] == "attack" and contact["nextId"] for rally in rallies for contact in rally["contacts"])
    assert any(contact["outcome"] == "error" and contact["end"] and contact["end"]["y"] < 0 for rally in rallies for contact in rally["contacts"])
