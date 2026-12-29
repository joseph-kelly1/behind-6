"""Follow the players on the camera's side of the net through one rally.

`track_rally` reads film and returns plain tracks in court metres. `name_tracks` names them
from the lineup, and needs no film, so a manual entry or a lineup change takes effect at once.
"""

from __future__ import annotations

from math import hypot

import av
import cv2
import numpy as np

from vision.placement import SAME_LOOK, ZONES, app_frame, clothes_gap, place, team_frame

SAMPLE_SECONDS = 0.2
READ_EVERY = 2           # read jersey numbers in one sample out of this many
BEFORE_SERVE = 3.0       # film to read before the rally starts, when most backs face the camera
MIN_MATCHES = 25         # background matches needed to trust the camera position
MAX_GAP = 1.0            # seconds a player can be hidden and keep the same track
MIN_TRACK_SAMPLES = 3
SERVE_WINDOW = (-0.7, 0.2)
HIDDEN_BEFORE = 1.6      # a player hidden this long before the serve still stood in the same place
MARGIN = 1.0             # metres outside the sidelines that still count
PLAYER_SPEED = 7.0       # metres per second, to rejoin a track after a gap
COLOUR_LIMIT = 28.0      # clothing colour distance that still looks like one player


class Camera:
    """Map each frame back to the frame the court was calibrated on. The phone may turn, not move."""

    def __init__(self, reference: np.ndarray):
        self._orb = cv2.ORB_create(2500)
        self._matcher = cv2.BFMatcher(cv2.NORM_HAMMING)
        self._reference = self._features(reference)
        self.lost = 0

    def _features(self, image):
        self._scale = image.shape[1] / 960
        small = cv2.resize(cv2.cvtColor(image, cv2.COLOR_BGR2GRAY), (960, round(image.shape[0] / self._scale)))
        points, described = self._orb.detectAndCompute(small, None)
        return np.float32([point.pt for point in points]).reshape(-1, 2) * self._scale, described

    def to_reference(self, image: np.ndarray) -> np.ndarray | None:
        points, described = self._features(image)
        if described is None or self._reference[1] is None or len(points) < MIN_MATCHES:
            return None
        pairs = [pair for pair in self._matcher.knnMatch(described, self._reference[1], k=2) if len(pair) == 2]
        good = [first for first, second in pairs if first.distance < 0.75 * second.distance]
        if len(good) < MIN_MATCHES:
            return None
        matrix, inliers = cv2.findHomography(points[[m.queryIdx for m in good]],
                                             self._reference[0][[m.trainIdx for m in good]], cv2.RANSAC, 4.0)
        return matrix if matrix is not None and int(inliers.sum()) >= MIN_MATCHES else None


def _frames(film, start: float, end: float):
    """Frames about SAMPLE_SECONDS apart, as (seconds, BGR image)."""
    with av.open(str(film)) as container:
        stream = container.streams.video[0]
        stream.cctx.thread_type = "AUTO"
        origin = float(stream.start_time * stream.time_base) if stream.start_time is not None else 0.0
        container.seek(int(max(0.0, start + origin) / stream.time_base), stream=stream)
        due = start
        for frame in container.decode(stream):
            if frame.pts is None:
                continue
            seconds = float(frame.pts * frame.time_base) - origin
            if seconds > end:
                return
            if seconds >= due - 1e-6:
                due = max(due + SAMPLE_SECONDS, seconds + SAMPLE_SECONDS / 2)
                yield seconds, frame.to_ndarray(format="bgr24")


def frame_at(film, seconds: float) -> np.ndarray:
    for _, image in _frames(film, seconds, seconds + 2):
        return image
    raise ValueError("The film has no frame at the calibration time")


def floor_matrix(calibration: dict) -> np.ndarray:
    """Film pixels to app court metres, from a saved calibration. Floor pixels get a positive third value."""
    points = calibration.get("points")
    if points:
        pixels = [point["pixel"] for point in points]
        court = [(point["court"]["x"], point["court"]["y"]) for point in points]
    else:
        pixels, court = calibration["corners"], [(0, 0), (9, 0), (9, 18), (0, 18)]
    matrix = cv2.getPerspectiveTransform(np.float32(pixels), np.float32(court))
    return matrix * np.sign(matrix[2] @ np.array([*np.mean(np.array(pixels, dtype=float), axis=0), 1.0]))


def _project(matrix: np.ndarray, x: float, y: float) -> tuple[float, float] | None:
    """Court position of a film pixel, or None at or above the floor's horizon."""
    out = matrix @ np.array([x, y, 1.0])
    return (float(out[0] / out[2]), float(out[1] / out[2])) if out[2] > 1e-9 else None


def _clothes(image, box) -> list[float]:
    """Median Lab colour of the shirt and of the legs."""
    x1, y1, x2, y2 = box
    tall, wide = y2 - y1, x2 - x1
    values = []
    for top, bottom in ((.2, .45), (.55, .72)):
        crop = image[max(0, int(y1 + top * tall)):max(1, int(y1 + bottom * tall)),
                     max(0, int(x1 + .3 * wide)):max(1, int(x1 + .7 * wide))]
        if crop.size == 0:
            return []
        values.extend(np.median(cv2.cvtColor(crop, cv2.COLOR_BGR2LAB).reshape(-1, 3), axis=0).tolist())
    return values


def _overlap(a, b) -> float:
    wide = min(a[2], b[2]) - max(a[0], b[0])
    tall = min(a[3], b[3]) - max(a[1], b[1])
    if wide <= 0 or tall <= 0:
        return 0.0
    shared = wide * tall
    return shared / ((a[2] - a[0]) * (a[3] - a[1]) + (b[2] - b[0]) * (b[3] - b[1]) - shared)


def track_rally(film, start: float, end: float, floor: np.ndarray, camera: Camera, people, near: bool = True,
                progress=None) -> dict:
    """Tracks on one side of the net. `floor` maps calibration frame pixels to app court metres."""
    live: list[dict] = []
    done: list[dict] = []
    view = None
    samples = unmapped = 0
    first = max(0.0, start - BEFORE_SERVE)
    for index, (seconds, image) in enumerate(_frames(film, first, end)):
        samples += 1
        found = camera.to_reference(image)
        view = found if found is not None else view
        if view is None:
            unmapped += 1
            continue
        height = image.shape[0]
        seen = []
        for person in people.find(image):
            box = person["box"]
            # Feet below the picture give no floor point.
            if box[3] >= height - 3:
                continue
            at = _project(floor @ view, (box[0] + box[2]) / 2, box[3])
            if at is None:
                continue
            left, depth = team_frame(at, near)
            if -MARGIN <= left <= 9 + MARGIN and -0.5 <= depth <= 14:
                seen.append({"box": box, "at": at, "clothes": _clothes(image, box)})
        _join(live, seen, seconds)
        for item in seen:
            track = item["track"]
            track["samples"].append([round(seconds, 3), round(item["at"][0], 2), round(item["at"][1], 2),
                                     *(round(value) for value in item["box"])])
            if item["clothes"]:
                track["clothes"].append(item["clothes"])
            crowded = any(other is not item and _overlap(item["box"], other["box"]) > 0.15 for other in seen)
            if index % READ_EVERY == 0 and not crowded:
                for number, weight in people.read_number(image, item["box"]).items():
                    track["votes"][number] = track["votes"].get(number, 0.0) + weight
        for track in [track for track in live if seconds - track["samples"][-1][0] > MAX_GAP]:
            live.remove(track)
            done.append(track)
        if progress is not None:
            progress(min(1.0, (seconds - first) / max(end - first, 0.1)))
    tracks = [
        {"id": index, "samples": track["samples"], "votes": {key: round(value, 2) for key, value in track["votes"].items()},
         "clothes": [round(float(value), 1) for value in np.median(np.array(track["clothes"]), axis=0)] if track["clothes"] else []}
        for index, track in enumerate(sorted((track for track in done + live if len(track["samples"]) >= MIN_TRACK_SAMPLES),
                                             key=lambda track: track["samples"][0][0]), 1)
    ]
    return {"tracks": tracks, "samples": samples, "unmapped": unmapped}


def _join(live: list[dict], seen: list[dict], seconds: float) -> None:
    """Give each person seen now the best open track, or a new one."""
    options = []
    for item_index, item in enumerate(seen):
        for track in live:
            last = track["samples"][-1]
            gap = seconds - last[0]
            overlap = _overlap(item["box"], last[3:7])
            moved = hypot(item["at"][0] - last[1], item["at"][1] - last[2])
            if overlap < 0.1 and moved > 0.4 + PLAYER_SPEED * gap:
                continue
            colour = _colour_gap(item["clothes"], track["clothes"][-1] if track["clothes"] else [])
            options.append((1 - overlap + 0.15 * moved + colour / 60, item_index, id(track), track))
    used_items, used_tracks = set(), set()
    for cost, item_index, track_id, track in sorted(options, key=lambda option: option[:3]):
        if cost > 1.8 or item_index in used_items or track_id in used_tracks:
            continue
        used_items.add(item_index)
        used_tracks.add(track_id)
        seen[item_index]["track"] = track
    for item in seen:
        if "track" not in item:
            item["track"] = {"samples": [], "votes": {}, "clothes": []}
            live.append(item["track"])


def _colour_gap(a, b) -> float:
    gap = clothes_gap(a, b)
    return 15.0 if gap is None else gap


def name_rallies(rallies: list[dict], numbers: dict[str, str | None]) -> dict[str, dict]:
    """Name the tracks of one team in every rally of a set.

    Each rally is {id, tracks, serve, positions, serving, near, entered}. The first pass uses the
    numbers, the rotation and the manual entries. The next ones add what each player wore in the
    rallies with a safe name, so one manual entry helps the whole set.
    """
    looks: dict[str, dict] = {}
    for _ in range(3):
        result = {}
        for rally in rallies:
            others = {player: _typical(worn, rally["id"]) for player, worn in looks.items()}
            result[rally["id"]] = name_tracks(
                rally["tracks"], rally["serve"], rally["positions"], numbers, rally["serving"], rally["near"],
                rally.get("entered"), {player: worn for player, worn in others.items() if worn} or None,
            )
        looks = _looks(rallies, result)
    return result


def _looks(rallies, result) -> dict[str, dict]:
    """Player id to {rally id: [clothes]}, from the names that are safe to learn from.

    Those are entries, read numbers, and clear names at the serve while the team receives. A
    serving team bunches at the net, and a piece rejoined later in the rally is a guess.
    """
    looks: dict[str, dict] = {}
    for rally in rallies:
        for track in rally["tracks"]:
            named = result[rally["id"]]["names"].get(track["id"])
            safe = named and (named["source"] != "rotation" or (named["clear"] and named["atServe"] and not rally["serving"]))
            if safe and track["clothes"]:
                sure = named["source"] != "rotation"
                looks.setdefault(named["playerId"], {}).setdefault(rally["id"], []).append((sure, track["clothes"]))
    return looks


def _typical(worn: dict, rally_id: str) -> list[float]:
    """The usual clothes in the other rallies, or nothing when they are not settled.

    A rally never confirms its own guess. Clothes known only from the rotation need two rallies
    that agree, so one wrong guess cannot teach the wrong clothes.
    """
    others = {key: items for key, items in worn.items() if key != rally_id}
    rows = [clothes for items in others.values() for sure, clothes in items if sure]
    if not rows:
        if len(others) < 2:
            return []
        rows = [clothes for items in others.values() for _, clothes in items]
    typical = [float(value) for value in np.median(np.array(rows), axis=0)]
    spread = float(np.median([clothes_gap(clothes, typical) for clothes in rows]))
    return typical if spread <= SAME_LOOK else []


def serve_samples(track: dict, serve: float) -> list:
    """Where a player stood at the serve, or just before when somebody then hid them."""
    at = [sample for sample in track["samples"] if SERVE_WINDOW[0] <= sample[0] - serve <= SERVE_WINDOW[1]]
    if len(at) < 2:
        before = [sample for sample in track["samples"] if sample[0] <= serve + SERVE_WINDOW[1]]
        at = before[-3:] if before and before[-1][0] - serve >= -HIDDEN_BEFORE else []
    return at if len(at) >= 2 else []


def name_tracks(tracks: list[dict], serve: float, positions: dict[int, str], numbers: dict[str, str | None],
                serving: bool, near: bool = True, entered: dict | None = None, looks: dict | None = None) -> dict:
    """Name tracks from the players standing at the serve, then rejoin tracks that broke later.

    Returns {"names": {track id: {playerId, position, source, clear, atServe}}, "missing": [court positions]}.
    """
    entered = entered or {}
    standing = []
    for track in tracks:
        at = serve_samples(track, serve)
        if at:
            point = team_frame((float(np.median([s[1] for s in at])), float(np.median([s[2] for s in at]))), near)
            standing.append({"id": track["id"], "point": point, "votes": track["votes"],
                             "clothes": track["clothes"]})
    if not positions:
        return {"names": {}, "missing": []}
    at_serve = {track["id"] for track in standing}
    names = place(standing, positions, numbers, serving, {key: value for key, value in entered.items() if key in at_serve}, looks)
    slot_of = {player: position for position, player in positions.items()}
    for key, player in entered.items():
        if key not in at_serve and player in slot_of:
            names[key] = {"playerId": player, "position": slot_of[player], "source": "entered", "clear": True}
    by_id = {track["id"]: track for track in tracks}
    known = {number for number in numbers.values() if number}
    for track in sorted(tracks, key=lambda item: item["samples"][0][0]):
        if track["id"] in names or track["id"] in entered or track["id"] in at_serve:
            continue
        found = _rejoin(track, names, by_id, numbers, known)
        if found is not None:
            player, source, clear = found
            names[track["id"]] = {"playerId": player, "position": slot_of[player], "source": source, "clear": clear}
    for key, item in names.items():
        item.pop("margin", None)
        item["atServe"] = key in at_serve
    placed = {names[key]["playerId"] for key in names if key in at_serve}
    return {"names": names, "missing": [position for position, player in positions.items() if player not in placed]}


def _rejoin(track, names, by_id, numbers, known):
    start, end = track["samples"][0][0], track["samples"][-1][0]
    votes = {number: weight for number, weight in track["votes"].items() if number in known}
    options = []
    for player in {item["playerId"] for item in names.values()}:
        parts = [by_id[key] for key, item in names.items() if item["playerId"] == player]
        if any(part["samples"][0][0] < end and part["samples"][-1][0] > start for part in parts):
            continue
        before = [part for part in parts if part["samples"][-1][0] <= start]
        if not before:
            continue
        last = max(before, key=lambda part: part["samples"][-1][0])["samples"][-1]
        gap = start - last[0]
        if hypot(track["samples"][0][1] - last[1], track["samples"][0][2] - last[2]) > 1.5 + PLAYER_SPEED * gap:
            continue
        own = votes.get(numbers.get(player) or "", 0.0)
        if votes and own < max(votes.values()):
            continue
        colour = min((_colour_gap(track["clothes"], part["clothes"]) for part in parts), default=99.0)
        options.append((own <= 0, colour, player))
    if not options:
        return None
    options.sort()
    unread, colour, player = options[0]
    if not unread:
        return player, "number", True
    if colour > COLOUR_LIMIT:
        return None
    clear = len(options) == 1 or options[1][1] - colour > 12
    return player, "rotation", clear


def match_entries(tracks: list[dict], entries: list[dict]) -> dict[int, str | None]:
    """Track id to player id for manual names saved as {time, x, y, playerId}.

    Names are kept by place and time, so they survive when the film is tracked again.
    A null player means somebody who is not playing.
    """
    found: dict[int, str | None] = {}
    for entry in entries:
        near = []
        for track in tracks:
            sample = min(track["samples"], key=lambda item: abs(item[0] - entry["time"]))
            away = hypot(sample[1] - entry["x"], sample[2] - entry["y"])
            if abs(sample[0] - entry["time"]) <= 0.5 and away <= 1.0:
                near.append((away, track["id"]))
        if near:
            found[min(near)[1]] = entry["playerId"]
    return found


def expected_points(positions: dict[int, str], near: bool = True) -> dict[str, tuple[float, float]]:
    """Where the rotation puts each player, for somebody the film does not show."""
    return {player: app_frame(ZONES[position], near) for position, player in positions.items()}
