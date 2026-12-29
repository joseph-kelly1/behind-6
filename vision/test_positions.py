import av
import cv2
import numpy as np
import pytest

from vision.placement import ZONES, on_court
from vision.positions import Camera, floor_matrix, frame_at, match_entries, name_rallies, name_tracks, track_rally

BLUE, NAVY = [70.0, 128, 110, 115, 133, 140], [10.0, 129, 122, 5, 129, 128]
LINEUP = ["a", "b", "c", "d", "e", "f"]
NUMBERS = {"a": "26", "b": None, "c": "30", "d": "99", "e": None, "f": "4"}


def track(key, points, votes=None, clothes=(), start=9.4):
    return {"id": key, "votes": votes or {}, "clothes": list(clothes),
            "samples": [[start + index * 0.2, x, y, 0, 0, 10, 20] for index, (x, y) in enumerate(points)]}


def rally(rotation, key="r1", entered=None, clothes=None, spread=1.0):
    positions = on_court(LINEUP, rotation)
    tracks = []
    for index, (position, player) in enumerate(positions.items(), 1):
        left, depth = ZONES[position]
        at = (4.5 + (left - 4.5) * spread, 9 - (4.5 + (depth - 4.5) * spread))
        tracks.append(track(index, [at] * 6, {NUMBERS[player]: 3.0} if NUMBERS[player] else {}, (clothes or {}).get(player, ())))
    return {"id": key, "tracks": tracks, "serve": 10.0, "positions": positions, "serving": False, "near": True, "entered": entered}


def test_a_track_that_breaks_after_the_serve_is_rejoined():
    first = rally(1, clothes={"b": BLUE, "e": NAVY})
    first["tracks"][4]["samples"] = first["tracks"][4]["samples"][:5]
    first["tracks"].append(track(7, [(2.0, 2.5)] * 5, clothes=NAVY, start=11.0))
    named = name_tracks(first["tracks"], 10.0, first["positions"], NUMBERS, False)
    assert named["names"][7]["playerId"] == "e"
    assert named["missing"] == []


def test_a_manual_name_carries_to_other_rallies_through_clothes():
    clothes = {"b": BLUE, "e": NAVY}
    bunched = rally(4, "r2", clothes=clothes, spread=0.05)
    for item in bunched["tracks"]:
        item["votes"] = {}
    alone = name_rallies([bunched], NUMBERS)["r2"]["names"]
    assert not all(item["clear"] for item in alone.values())
    named = name_rallies([rally(1, "r1", entered={2: "b", 5: "e"}, clothes=clothes), bunched], NUMBERS)["r2"]["names"]
    wanted = {player: key for key, player in enumerate(bunched["positions"].values(), 1)}
    assert named[wanted["b"]]["playerId"] == "b"
    assert named[wanted["e"]]["playerId"] == "e"


def test_a_player_hidden_just_before_the_serve_still_counts():
    first = rally(1)
    first["tracks"][1]["samples"] = [[8.0 + index * 0.2, *sample[1:]] for index, sample in enumerate(first["tracks"][1]["samples"])]
    named = name_tracks(first["tracks"], 10.0, first["positions"], NUMBERS, False)
    assert named["names"][2]["playerId"] == "b" and named["missing"] == []
    late = name_tracks(first["tracks"], 11.5, first["positions"], NUMBERS, False)
    assert 2 not in late["names"]


def test_one_guess_from_the_rotation_does_not_teach_clothes():
    clothes = {"b": BLUE, "e": NAVY}
    bunched = rally(4, "r9", clothes=clothes, spread=0.05)
    for item in bunched["tracks"]:
        item["votes"] = {}
    wanted = {player: key for key, player in enumerate(bunched["positions"].values(), 1)}

    def names(count, serving=False):
        rallies = [{**rally(1, f"r{index}", clothes=clothes), "serving": serving} for index in range(count)]
        return name_rallies([*rallies, bunched], NUMBERS)["r9"]["names"]

    assert names(1) == names(0)
    assert names(2, serving=True)[wanted["b"]]["clear"] is False
    assert names(2)[wanted["b"]]["playerId"] == "b"


def test_manual_names_find_their_track_by_place_and_time():
    tracks = [track(1, [(1, 1)] * 6), track(2, [(5, 5)] * 6)]
    entries = [{"time": 10.0, "x": 5.2, "y": 5.1, "playerId": "a"}, {"time": 10.0, "x": 1.1, "y": 1.0, "playerId": None},
               {"time": 30.0, "x": 1.0, "y": 1.0, "playerId": "b"}]
    assert match_entries(tracks, entries) == {2: "a", 1: None}


def test_reference_points_and_corners_give_the_same_floor():
    corners = [[200, 900], [1700, 900], [1200, 400], [700, 400]]
    full = floor_matrix({"corners": corners})
    back = np.linalg.inv(full)

    def pixel(x, y):
        out = back @ np.array([x, y, 1.0])
        return [float(out[0] / out[2]), float(out[1] / out[2])]

    points = [{"pixel": pixel(x, y), "court": {"x": x, "y": y}} for x, y in ((0, 6), (9, 6), (9, 9), (0, 9))]
    partial = floor_matrix({"points": points})
    for matrix in (full, partial):
        out = matrix @ np.array([*pixel(4.5, 7.5), 1.0])
        assert out[2] > 0
        assert out[:2] / out[2] == pytest.approx([4.5, 7.5], abs=1e-2)


@pytest.fixture
def scene():
    random = np.random.default_rng(6)
    picture = np.full((720, 1400, 3), 90, np.uint8)
    for _ in range(500):
        x, y = random.integers(0, 1380), random.integers(0, 700)
        cv2.rectangle(picture, (int(x), int(y)), (int(x + random.integers(6, 40)), int(y + random.integers(6, 30))),
                      tuple(int(value) for value in random.integers(0, 255, 3)), -1)
    return picture


def test_the_camera_follows_a_pan(scene):
    camera = Camera(scene[:, 0:1280])
    matrix = camera.to_reference(scene[:, 80:1360])
    out = matrix @ np.array([600, 400, 1.0])
    assert out[:2] / out[2] == pytest.approx([680, 400], abs=2)
    assert camera.to_reference(np.zeros((720, 1280, 3), np.uint8)) is None


class OnePerson:
    """Stands at one court place while the camera pans."""

    def __init__(self, places):
        self.places = iter(places)

    def find(self, image):
        x, y = next(self.places)
        return [{"box": [x - 20, y - 120, x + 20, y], "score": 0.9}]

    def read_number(self, image, box):
        return {"9": 0.8}


def test_a_player_keeps_one_place_while_the_camera_pans(scene, tmp_path):
    film = tmp_path / "pan.mp4"
    shifts = [0] * 10 + [60] * 20
    with av.open(str(film), "w") as output:
        stream = output.add_stream("libx264", rate=10)
        stream.cctx.width, stream.cctx.height, stream.cctx.pix_fmt = 1280, 720, "yuv420p"
        for shift in shifts:
            for packet in stream.encode(av.VideoFrame.from_ndarray(scene[:, shift:shift + 1280].copy(), format="bgr24")):
                output.mux(packet)
        for packet in stream.encode():
            output.mux(packet)
    floor = floor_matrix({"corners": [[100, 700], [1200, 700], [800, 300], [500, 300]]})
    people = OnePerson([(640 - shifts[index], 640) for index in range(0, 30, 2)])
    found = track_rally(film, 1.0, 2.8, floor, Camera(frame_at(film, 0)), people)
    assert found["unmapped"] == 0
    assert len(found["tracks"]) == 1
    places = np.array([sample[1:3] for sample in found["tracks"][0]["samples"]])
    assert np.ptp(places, axis=0).max() < 0.1
    assert found["tracks"][0]["votes"]["9"] > 2
