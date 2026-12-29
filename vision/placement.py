"""Decide who each tracked player is from jersey numbers, the rotation and manual entries.

At the serve the six players of a team must stand in rotational order. A player with no
number still has a position, so the order names them when the numbers cannot.
"""

from __future__ import annotations

from math import hypot, sqrt

# Court positions 1 to 6 as (metres from the team's own left sideline, metres from the net).
ZONES = {1: (7.5, 7.0), 2: (7.5, 2.0), 3: (4.5, 2.0), 4: (1.5, 2.0), 5: (1.5, 7.0), 6: (4.5, 7.0)}
# (front, back): the front row player must be nearer the net.
FRONT_BACK = ((4, 5), (3, 6), (2, 1))
# (left, right): the first player must be nearer the team's left sideline.
LEFT_RIGHT = ((4, 3), (3, 2), (5, 6), (6, 1))

TOLERANCE = 0.3          # metres of overlap put down to the foot point and the map
OVERLAP_COST = 2.0       # per metre of overlap past the tolerance
ZONE_COST = 0.35         # per metre from the middle of the zone
MISSING_COST = 4.0       # for a position with no tracked player
NUMBER_COST = 6.0        # for a full strength reading that names somebody else
NUMBER_GAIN = 4.0        # for a full strength reading that names this player
LOOK_COST = 4.0          # for clothes that do not match how this player looked before
FULL_VOTES = 2.0         # jersey votes that count as full strength
HIDDEN_SERVER_COST = 1.5  # the server often stands behind the camera
KEPT = 200               # best answers kept to compare
PART_READ = 0.5          # what one digit of a two digit number is worth
SAME_LOOK = 14.0         # clothes this close count as the same player
CLEAR_MARGIN = 1.5       # cost gap to the next best answer that makes a name clear


def on_court(lineup: list[str], rotation: int) -> dict[int, str]:
    """Court position to player id. `lineup` holds the starting slots and `rotation` the serving slot."""
    if len(lineup) != 6:
        return {}
    return {position: lineup[(int(rotation) - 1 + position - 1) % 6] for position in ZONES}


def team_frame(point: tuple[float, float], near: bool) -> tuple[float, float]:
    """App court metres to (from the team's own left sideline, from the net)."""
    x, y = point
    return (x, 9 - y) if near else (9 - x, y - 9)


def app_frame(point: tuple[float, float], near: bool) -> tuple[float, float]:
    x, depth = point
    return (x, 9 - depth) if near else (9 - x, 9 + depth)


def place(tracks: list[dict], positions: dict[int, str], numbers: dict[str, str | None],
          serving: bool, entered: dict | None = None, looks: dict | None = None) -> dict:
    """Match tracks to the six positions.

    Each track is {id, point: (left, depth) in the team frame, votes: {number: weight}, clothes}.
    `looks` holds the clothes each player wore in other rallies.
    `entered` maps a track id to a player id, or to None for somebody who is not playing.
    Returns {track id: {playerId, position, source, clear, margin}} for the matched tracks.
    """
    entered = {key: value for key, value in (entered or {}).items() if value is None or value in positions.values()}
    known = {number for number in numbers.values() if number}
    usable = [{**track, "votes": _whole_numbers(track.get("votes") or {}, known)}
              for track in tracks if not (track["id"] in entered and entered[track["id"]] is None)]
    slot_of = {player: position for position, player in positions.items()}
    fixed = {slot_of[player]: key for key, player in entered.items() if player}
    single = {
        (track["id"], position): _single_cost(track, position, positions[position], numbers, known, serving, looks)
        for track in usable for position in positions
    }
    points = {track["id"]: track["point"] for track in usable}
    order = sorted(positions, key=lambda position: position not in fixed)
    answers: list[tuple[float, dict]] = []

    def search(index: int, cost: float, chosen: dict) -> None:
        # A later position can lower the cost by a number match, at most once each.
        if len(answers) >= KEPT and cost - NUMBER_GAIN * (len(order) - index) >= answers[-1][0]:
            return
        if index == len(order):
            answers.append((cost, dict(chosen)))
            answers.sort(key=lambda item: item[0])
            del answers[KEPT:]
            return
        position = order[index]
        if position in fixed:
            options = [fixed[position]] if fixed[position] in points else [None]
        else:
            taken = {*chosen.values(), *fixed.values()}
            options = sorted((key for key in points if key not in taken), key=lambda key: single[key, position])
            options.append(None)
        for key in options:
            if key is None:
                chosen[position] = None
                search(index + 1, cost + (HIDDEN_SERVER_COST if serving and position == 1 else MISSING_COST), chosen)
            else:
                extra = single[key, position] + _order_cost(position, points[key], chosen, points, serving)
                chosen[position] = key
                search(index + 1, cost + extra, chosen)
            del chosen[position]

    search(0, 0.0, {})
    best_cost, best = answers[0]
    votes = {track["id"]: track["votes"] for track in usable}
    worn = {track["id"]: track.get("clothes") or [] for track in usable}
    # With somebody hidden, the order alone can hand their name to a neighbour.
    hidden = any(key is None and not (serving and position == 1) for position, key in best.items())
    result = {}
    for position, key in best.items():
        if key is None:
            continue
        player = positions[position]
        others = [cost for cost, answer in answers if answer.get(position) != key]
        margin = (min(others) - best_cost) if others else float("inf")
        if key in entered:
            source, clear = "entered", True
        else:
            read = _leader(votes[key], known)
            source = "number" if read is not None and read == numbers.get(player) else "rotation"
            gap = clothes_gap(worn[key], (looks or {}).get(player) or [])
            clear = margin >= CLEAR_MARGIN and (not hidden or source == "number" or (gap is not None and gap <= SAME_LOOK))
        result[key] = {"playerId": player, "position": position, "source": source, "clear": clear,
                       "margin": round(min(margin, 99.0), 2)}
    return result


def _whole_numbers(votes: dict, known: set) -> dict:
    """Count a lone digit toward the only number in the lineup that has it, as when a player is half turned."""
    result = {number: weight for number, weight in votes.items() if number in known}
    for digit, weight in votes.items():
        owners = [number for number in known if len(digit) == 1 and digit in number]
        if digit not in known and len(owners) == 1:
            result[owners[0]] = result.get(owners[0], 0.0) + PART_READ * weight
    return result


def _leader(votes: dict, known: set) -> str | None:
    """The most read number that belongs to this team, unless two are level."""
    ranked = sorted(((weight, number) for number, weight in votes.items() if number in known), reverse=True)
    if not ranked or (len(ranked) > 1 and ranked[0][0] == ranked[1][0]):
        return None
    return ranked[0][1]


def clothes_gap(a: list[float], b: list[float]) -> float | None:
    """Mean colour distance of the shirt and the legs, or None when either is unknown."""
    if not a or not b:
        return None
    return sum(sqrt(sum((x - y) ** 2 for x, y in zip(a[part:part + 3], b[part:part + 3]))) for part in (0, 3)) / 2


def _look_cost(clothes, player, looks) -> float:
    gap = clothes_gap(clothes, (looks or {}).get(player) or [])
    if gap is None:
        return 0.35 * LOOK_COST if looks else 0.0
    return LOOK_COST * min(1.0, max(0.0, gap - 8) / 30)


def _single_cost(track, position, player, numbers, known, serving, looks=None) -> float:
    left, depth = track["point"]
    if position == 1 and serving:
        # The server may stand anywhere behind the end line.
        cost = ZONE_COST * max(0.0, 8.5 - depth)
    else:
        zone = ZONES[position]
        cost = ZONE_COST * hypot(left - zone[0], depth - zone[1])
        cost += OVERLAP_COST * max(0.0, depth - 9.3)
    cost += _look_cost(track.get("clothes"), player, looks)
    total = sum(weight for number, weight in (track.get("votes") or {}).items() if number in known)
    if total > 0:
        own = (track["votes"].get(numbers.get(player)) or 0.0) if numbers.get(player) else 0.0
        strength = min(1.0, total / FULL_VOTES)
        cost += strength * (NUMBER_COST * (1 - own / total) - NUMBER_GAIN * (own / total))
    return cost


def _order_cost(position, point, chosen, points, serving) -> float:
    cost = 0.0
    for axis, pairs in ((1, FRONT_BACK), (0, LEFT_RIGHT)):
        for first, second in pairs:
            if position not in (first, second) or (serving and 1 in (first, second)):
                continue
            other = chosen.get(second if position == first else first)
            if other is None:
                continue
            a, b = (point, points[other]) if position == first else (points[other], point)
            cost += OVERLAP_COST * max(0.0, a[axis] - b[axis] - TOLERANCE)
    return cost
