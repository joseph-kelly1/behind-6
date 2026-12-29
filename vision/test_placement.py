import pytest

from vision.placement import ZONES, on_court, place, team_frame

LINEUP = ["a", "b", "c", "d", "e", "f"]
NUMBERS = {"a": "26", "b": None, "c": "30", "d": "99", "e": None, "f": "4"}


def standing(positions, skip=(), votes=True):
    return [
        {"id": index, "point": ZONES[position], "clothes": [],
         "votes": {NUMBERS[player]: 3.0} if votes and NUMBERS[player] else {}}
        for index, (position, player) in enumerate(positions.items(), 1) if player not in skip
    ]


def test_the_rotation_moves_players_through_the_positions():
    assert on_court(LINEUP, 1)[1] == "a"
    assert on_court(LINEUP, 3) == {1: "c", 2: "d", 3: "e", 4: "f", 5: "a", 6: "b"}
    assert on_court(LINEUP[:5], 1) == {}


@pytest.mark.parametrize("rotation", range(1, 7))
def test_two_players_without_numbers_are_told_apart_by_the_rotation(rotation):
    positions = on_court(LINEUP, rotation)
    placed = place(standing(positions), positions, NUMBERS, serving=False)
    assert {key: item["playerId"] for key, item in placed.items()} == dict(enumerate(positions.values(), 1))
    by_player = {item["playerId"]: item for item in placed.values()}
    assert by_player["b"]["source"] == by_player["e"]["source"] == "rotation"
    assert by_player["d"]["source"] == "number"
    assert all(item["clear"] for item in placed.values())


def test_serve_receive_shape_keeps_rotational_order():
    # From club film: the setter stands at the net on the left and three players pass.
    positions = on_court(["x", "f", "a", "b", "c", "d"], 1)
    points = {"b": (1.0, 1.0), "c": (3.6, 2.1), "a": (2.1, 4.3), "d": (4.3, 4.7), "x": (6.3, 4.2), "f": (8.6, 2.8)}
    tracks = [{"id": player, "point": point, "votes": {NUMBERS[player]: 3.0} if NUMBERS.get(player) else {}, "clothes": []}
              for player, point in points.items()]
    placed = place(tracks, positions, {**NUMBERS, "x": None}, serving=False)
    assert all(item["playerId"] == key for key, item in placed.items())
    assert len(placed) == 6


def test_a_manual_entry_beats_the_number_and_the_rotation():
    positions = on_court(LINEUP, 1)
    tracks = standing(positions)
    swapped = {2: "c", 3: "b"}
    placed = place(tracks, positions, NUMBERS, serving=False, entered=swapped)
    assert placed[2]["playerId"] == "c" and placed[2]["source"] == "entered" and placed[2]["clear"]
    assert placed[3]["playerId"] == "b"


def test_somebody_entered_as_not_playing_is_never_named():
    positions = on_court(LINEUP, 1)
    tracks = [*standing(positions), {"id": 9, "point": (4.4, 6.9), "votes": {}, "clothes": []}]
    placed = place(tracks, positions, NUMBERS, serving=False, entered={9: None})
    assert 9 not in placed and len(placed) == 6


def test_a_server_behind_the_camera_leaves_position_one_empty():
    positions = on_court(LINEUP, 2)  # b serves and has no number
    placed = place(standing(positions, skip=("b",)), positions, NUMBERS, serving=True)
    assert len(placed) == 5
    assert "b" not in {item["playerId"] for item in placed.values()}


def test_clothes_name_a_player_when_the_team_is_bunched():
    positions = on_court(LINEUP, 1)
    blue, navy = [70.0, 128, 110, 115, 133, 140], [10.0, 129, 122, 5, 129, 128]
    tracks = [{"id": 1, "point": (4.6, 1.0), "votes": {}, "clothes": navy},
              {"id": 2, "point": (4.4, 1.0), "votes": {}, "clothes": blue}]
    white = [160.0, 130, 129, 60, 131, 138]
    looks = {player: white for player in "acdf"} | {"b": blue, "e": navy}
    placed = place(tracks, positions, NUMBERS, serving=True, looks=looks)
    assert placed[1]["playerId"] == "e" and placed[2]["playerId"] == "b"


def test_a_number_from_the_other_team_is_ignored():
    positions = on_court(LINEUP, 1)
    tracks = standing(positions)
    tracks[1]["votes"] = {"12": 5.0}
    assert place(tracks, positions, NUMBERS, serving=False)[2]["playerId"] == "b"


def test_the_far_team_faces_the_camera():
    assert team_frame((1.0, 8.0), near=True) == (1.0, 1.0)
    assert team_frame((1.0, 10.0), near=False) == (8.0, 1.0)


def test_a_hidden_player_makes_a_neighbour_unsure():
    # From club film: the setter was hidden at the serve and a middle got the setter's name.
    positions = on_court(LINEUP, 4)
    tracks = [{**track, "votes": {}} for track in standing(positions, skip=("b",))]
    placed = place(tracks, positions, NUMBERS, serving=False)
    assert len(placed) == 5 and not any(item["clear"] for item in placed.values())


def test_half_a_number_counts_toward_the_only_player_who_has_that_digit():
    positions = on_court(LINEUP, 1)
    tracks = [{**track, "votes": {}} for track in standing(positions)]
    tracks[2]["votes"] = {"3": 1.0}   # only 30 has a 3
    tracks[1]["votes"] = {"9": 1.0, "7": 1.0}   # one belongs to 99 and one to nobody
    placed = place(tracks, positions, NUMBERS, serving=False)
    assert placed[3] == {**placed[3], "playerId": "c", "source": "number"}
    assert placed[2]["playerId"] == "b" and placed[2]["source"] == "rotation"
