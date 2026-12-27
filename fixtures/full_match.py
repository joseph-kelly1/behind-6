"""Fictional full match used to reconcile Stage 2 statistics."""

from __future__ import annotations

from scoring.rotations import next_rotation

HOME_PLAYERS = [
    {"id": "n1", "name": "Nora Ellis", "number": "1"},
    {"id": "n2", "name": "Pia Romero", "number": "4"},
    {"id": "n3", "name": "Soren Blake", "number": "6"},
    {"id": "n4", "name": "Imani Cole", "number": "8"},
    {"id": "n5", "name": "Jules Hart", "number": "10"},
    {"id": "n6", "name": "Remy Shah", "number": "12"},
    {"id": "n7", "name": "Eden Walsh", "number": "15"},
    {"id": "n8", "name": "Chris Adeyemi", "number": "17"},
]

AWAY_PLAYERS = [
    {"id": "r1", "name": "Lina Petrov", "number": "2"},
    {"id": "r2", "name": "Omar Singh", "number": "3"},
    {"id": "r3", "name": "Bea Navarro", "number": "5"},
    {"id": "r4", "name": "Theo Grant", "number": "7"},
    {"id": "r5", "name": "Mira Solis", "number": "9"},
    {"id": "r6", "name": "Kian Brooks", "number": "11"},
    {"id": "r7", "name": "Ada Quinn", "number": "14"},
    {"id": "r8", "name": "Felix Ward", "number": "16"},
]

HOME_LINEUP = ["n1", "n2", "n3", "n4", "n5", "n6"]
AWAY_LINEUP = ["r1", "r2", "r3", "r4", "r5", "r6"]


def _contact(cid, time, team, player_id, skill, outcome, **extra):
    row = {
        "id": cid,
        "time": time,
        "team": team,
        "playerId": player_id,
        "skill": skill,
        "outcome": outcome,
        "grade": extra.pop("grade", ""),
        "phase": extra.pop("phase", ""),
        "origin": extra.pop("origin", None),
        "end": extra.pop("end", None),
        "nextId": extra.pop("nextId", None),
    }
    row.update(extra)
    return row


def _xy(x, y):
    return {"x": x, "y": y}


class _Ids:
    def __init__(self, prefix: str):
        self.prefix = prefix
        self.n = 0

    def next(self) -> str:
        self.n += 1
        return f"{self.prefix}{self.n}"


def _server_id(server, home_rotation, away_rotation):
    if server == "home":
        return HOME_LINEUP[home_rotation - 1]
    return AWAY_LINEUP[away_rotation - 1]


def _hitter(team, rotation, offset=1):
    lineup = HOME_LINEUP if team == "home" else AWAY_LINEUP
    slot = ((rotation - 1 + offset) % 6)
    return lineup[slot]


def _setter(team):
    return "n3" if team == "home" else "r5"


def _receiver(team, rotation):
    lineup = HOME_LINEUP if team == "home" else AWAY_LINEUP
    return lineup[(rotation + 4) % 6]


def _render_rally(ids, start, winner, cause, special, state):
    server = state["server"]
    receiver = "away" if server == "home" else "home"
    server_player = _server_id(server, state["homeRotation"], state["awayRotation"])
    recv_rotation = state["homeRotation"] if receiver == "home" else state["awayRotation"]
    serve_rotation = state["homeRotation"] if server == "home" else state["awayRotation"]
    contacts = []
    t = start + 0.15
    rid_contacts = []

    def add(team, player_id, skill, outcome, **extra):
        nonlocal t
        contact = _contact(ids.next(), t, team, player_id, skill, outcome, **extra)
        contacts.append(contact)
        t += 0.45
        return contact

    if special == "replay":
        add(server, server_player, "serve", "play", phase="serve", type="float")
        return contacts
    if cause == "ace" or special == "ace":
        add(server, server_player, "serve", "ace", phase="serve", type="jump", origin=_xy(4.5, 0.4 if server == "home" else 17.6), end=_xy(1.2, 16.8 if server == "home" else 1.1))
        return contacts
    if cause == "serveError" or special == "serveError":
        add(server, server_player, "serve", "error", phase="serve", type="float", origin=_xy(4.4, 0.4 if server == "home" else 17.5), end=_xy(4.8, 8.4))
        return contacts
    if special == "loneServeWin":
        add(server, server_player, "serve", "play", phase="serve", type="jump")
        return contacts
    if special == "receptionError":
        add(server, server_player, "serve", "play", phase="serve", type="float")
        add(receiver, _receiver(receiver, recv_rotation), "reception", "error", grade="0", phase="reception")
        return contacts
    if special == "noAttack":
        add(server, server_player, "serve", "play", phase="serve")
        add(receiver, _receiver(receiver, recv_rotation), "reception", "play", grade="1", phase="reception")
        add(receiver, _setter(receiver), "set", "error", phase="reception")
        return contacts
    if special == "unknownKill":
        add(server, server_player, "serve", "play", phase="serve")
        add(receiver, _receiver(receiver, recv_rotation), "reception", "play", grade="2", phase="reception")
        setter = add(receiver, _setter(receiver), "set", "play", phase="reception", assist=True)
        attack = add(receiver, None, "attack", "kill", phase="reception", type="spike")
        setter["linkedId"] = attack["id"]
        setter["nextId"] = attack["id"]
        return contacts
    if special == "unknownGrade":
        add(server, server_player, "serve", "play", phase="serve")
        add(receiver, _receiver(receiver, recv_rotation), "reception", "play", grade="", phase="reception")
        setter = add(receiver, _setter(receiver), "set", "play", phase="reception")
        attack = add(receiver, _hitter(receiver, recv_rotation), "attack", "kill" if winner == receiver else "play", phase="reception")
        setter["linkedId"] = attack["id"]
        if winner != receiver:
            add(server, _hitter(server, serve_rotation), "attack", "kill", phase="transition")
        return contacts
    if special == "blockSolo":
        add(server, server_player, "serve", "play", phase="serve")
        add(receiver, _receiver(receiver, recv_rotation), "reception", "play", grade="3", phase="reception")
        setter = add(receiver, _setter(receiver), "set", "play", phase="reception", assist=True)
        attack = add(receiver, _hitter(receiver, recv_rotation), "attack", "play", phase="reception")
        setter["linkedId"] = attack["id"]
        blocker = _hitter(server, serve_rotation, 2)
        add(server, blocker, "block", "kill", phase="reception", blockCredit="solo", participants=[blocker])
        return contacts
    if special == "blockAssist":
        add(server, server_player, "serve", "play", phase="serve")
        add(receiver, _receiver(receiver, recv_rotation), "reception", "play", grade="2", phase="reception")
        setter = add(receiver, _setter(receiver), "set", "play", phase="reception", assist=True)
        attack = add(receiver, _hitter(receiver, recv_rotation), "attack", "play", phase="reception")
        setter["linkedId"] = attack["id"]
        b1 = _hitter(server, serve_rotation, 1)
        b2 = _hitter(server, serve_rotation, 2)
        add(server, b1, "block", "kill", phase="reception", blockCredit="assist", participants=[b1, b2])
        add(server, b2, "block", "kill", phase="reception", blockCredit="assist", participants=[b1, b2])
        return contacts
    if special == "clipBlockKill":
        add(server, server_player, "serve", "play", phase="serve")
        add(receiver, _receiver(receiver, recv_rotation), "reception", "play", grade="3", phase="reception")
        setter = add(receiver, _setter(receiver), "set", "play", phase="reception", assist=True)
        attack = add(
            receiver,
            _hitter(receiver, recv_rotation),
            "attack",
            "kill",
            phase="reception",
            type="spike",
            end=_xy(8.7, -0.4 if receiver == "away" else 18.4),
        )
        setter["linkedId"] = attack["id"]
        add(server, _hitter(server, serve_rotation, 2), "block", "play", phase="reception", blockCredit="touch")
        return contacts
    if special == "disputedDig":
        add(server, server_player, "serve", "play", phase="serve")
        add(receiver, _receiver(receiver, recv_rotation), "reception", "play", grade="2", phase="reception")
        setter = add(receiver, _setter(receiver), "set", "play", phase="reception", assist=True)
        attack = add(receiver, _hitter(receiver, recv_rotation), "attack", "play", phase="reception", nextId=None)
        setter["linkedId"] = attack["id"]
        dig = add(server, _hitter(server, serve_rotation, 4), "dig", "dig", phase="transition", opportunity=True, disputed=True, controlled=True)
        attack["nextId"] = dig["id"]
        add(server, _setter(server), "set", "play", phase="transition")
        add(server, _hitter(server, serve_rotation), "attack", "kill" if winner == server else "error", phase="transition")
        return contacts
    if special == "transition":
        add(server, server_player, "serve", "play", phase="serve")
        add(receiver, _receiver(receiver, recv_rotation), "reception", "play", grade="3", phase="reception")
        setter = add(receiver, _setter(receiver), "set", "play", phase="reception", assist=True)
        attack = add(receiver, _hitter(receiver, recv_rotation), "attack", "play", phase="reception")
        setter["linkedId"] = attack["id"]
        dig = add(server, _hitter(server, serve_rotation, 5), "dig", "dig", phase="transition", opportunity=True, controlled=True)
        attack["nextId"] = dig["id"]
        set2 = add(server, _setter(server), "set", "play", phase="transition", assist=True)
        kill = add(server, _hitter(server, serve_rotation), "attack", "kill", phase="transition")
        set2["linkedId"] = kill["id"]
        return contacts

    add(server, server_player, "serve", "play", phase="serve", type="float")
    grade = "3" if cause == "kill" else "2"
    add(receiver, _receiver(receiver, recv_rotation), "reception", "play", grade=grade, phase="reception")
    setter = add(receiver, _setter(receiver), "set", "play", phase="reception", assist=cause == "kill" and winner == receiver)
    if winner == receiver and cause == "kill":
        attack = add(receiver, _hitter(receiver, recv_rotation), "attack", "kill", phase="reception", type="spike")
        setter["linkedId"] = attack["id"]
        setter["assist"] = True
    elif winner == server and cause == "kill":
        attack = add(receiver, _hitter(receiver, recv_rotation), "attack", "play", phase="reception")
        setter["linkedId"] = attack["id"]
        add(server, _hitter(server, serve_rotation, 5), "dig", "dig", phase="transition", opportunity=True, controlled=False)
        add(server, _hitter(server, serve_rotation), "attack", "kill", phase="transition")
    elif cause == "attackError":
        attack = add(receiver if winner == server else server, _hitter(receiver if winner == server else server, recv_rotation if winner == server else serve_rotation), "attack", "error", phase="reception")
        setter["linkedId"] = attack["id"]
    else:
        attack = add(receiver, _hitter(receiver, recv_rotation), "attack", "play", phase="reception")
        setter["linkedId"] = attack["id"]
        if winner == server:
            add(server, _hitter(server, serve_rotation), "attack", "kill", phase="transition")
    return contacts


def _advance(state, winner):
    if winner not in ("home", "away"):
        return
    if winner == "home":
        state["homeScore"] += 1
    else:
        state["awayScore"] += 1
    if winner != state["server"]:
        if winner == "home":
            state["homeRotation"] = next_rotation(state["homeRotation"])
        else:
            state["awayRotation"] = next_rotation(state["awayRotation"])
        state["server"] = winner


def _build_set(set_id, name, near, first_server, plan, changes=None):
    ids = _Ids(set_id.replace("-", "") + "c")
    state = {
        "homeScore": 0,
        "awayScore": 0,
        "homeRotation": 1,
        "awayRotation": 1,
        "server": first_server,
        "near": near,
    }
    rallies = []
    start = 2.0
    applied = {item["rallyId"]: item for item in (changes or [])}
    for index, point in enumerate(plan, start=1):
        rally_id = f"{set_id}-r{index}"
        if rally_id in applied and applied[rally_id]["kind"] == "switch":
            state["near"] = "away" if state["near"] == "home" else "home"
        contacts = _render_rally(
            ids,
            start,
            point["winner"],
            point.get("cause", "kill"),
            point.get("special"),
            state,
        )
        rallies.append(
            {
                "id": rally_id,
                "start": start,
                "end": start + 3.4,
                "winner": point["winner"],
                "confirmed": point.get("confirmed", True),
                "cause": point.get("cause", "unknown"),
                "contacts": contacts,
            }
        )
        _advance(state, point["winner"] if point.get("confirmed", True) else None)
        start += 6.0
    return {
        "id": set_id,
        "name": name,
        "videoId": None,
        "duration": start + 4.0,
        "fps": 30.0,
        "near": near,
        "firstServer": first_server,
        "homeLineup": list(HOME_LINEUP),
        "awayLineup": list(AWAY_LINEUP),
        "homeRotation": 1,
        "awayRotation": 1,
        "homeSetters": [3],
        "awaySetters": [5],
        "complete": True,
        "changes": list(changes or []),
        "rallies": rallies,
    }


def _plan_set(home_target, away_target, extras):
    plan = []
    home = 0
    away = 0
    toggle = 0
    extras = dict(extras)
    while home < home_target or away < away_target:
        point_no = home + away + 1
        special = extras.pop(point_no, None)
        if special == "replay":
            plan.append({"winner": "replay", "cause": "unknown", "special": "replay"})
            continue
        if home >= home_target:
            winner = "away"
        elif away >= away_target:
            winner = "home"
        else:
            winner = "home" if toggle % 3 else "away"
            toggle += 1
        if winner == "home" and home >= home_target:
            winner = "away"
        if winner == "away" and away >= away_target:
            winner = "home"
        cause = "kill"
        if special in ("ace", "serveError", "receptionError", "blockSolo", "blockAssist", "unknownKill", "clipBlockKill", "transition", "disputedDig", "unknownGrade", "noAttack", "loneServeWin"):
            if special == "ace":
                cause = "ace"
            elif special == "serveError":
                cause = "serveError"
            elif special == "receptionError":
                cause = "receptionError"
            elif special in ("blockSolo", "blockAssist"):
                cause = "block"
            elif special == "noAttack":
                cause = "otherError"
            elif special == "loneServeWin":
                cause = "unknown"
            elif special == "unknownKill":
                cause = "kill"
            elif special == "clipBlockKill":
                cause = "kill"
            elif special in ("transition", "disputedDig", "unknownGrade"):
                cause = "kill"
        if special == "serveError":
            winner = "away" if winner == "home" else winner
        plan.append({"winner": winner, "cause": cause, "special": special})
        if winner == "home":
            home += 1
        elif winner == "away":
            away += 1
    return plan


def full_match_project() -> dict:
    set1_extras = {
        1: "unknownKill",
        4: "ace",
        7: "serveError",
        9: "replay",
        12: "blockSolo",
        15: "transition",
        18: "unknownGrade",
        22: "clipBlockKill",
        28: "receptionError",
    }
    set2_extras = {
        3: "blockAssist",
        6: "noAttack",
        11: "disputedDig",
        14: "ace",
        19: "serveError",
        24: "transition",
    }
    set3_extras = {
        2: "loneServeWin",
        5: "blockSolo",
        8: "unknownKill",
        10: "replay",
    }
    set3_changes = [
        {
            "id": "fm-set-3-sw1",
            "rallyId": "fm-set-3-r9",
            "kind": "switch",
            "reason": "deciding set change of ends",
        },
        {
            "id": "fm-set-3-cp1",
            "rallyId": "fm-set-3-r9",
            "kind": "checkpoint",
            "homeScore": 5,
            "awayScore": 3,
            "reason": "scorebook check at the change of ends",
        },
    ]
    return {
        "version": 1,
        "revision": 1,
        "name": "Northline vs Redcedar full match",
        "rubricVersion": "club-1",
        "home": {"name": "Northline", "players": HOME_PLAYERS},
        "away": {"name": "Redcedar", "players": AWAY_PLAYERS},
        "sets": [
            _build_set("fm-set-1", "Set 1", "home", "home", _plan_set(25, 21, set1_extras)),
            _build_set("fm-set-2", "Set 2", "away", "away", _plan_set(22, 25, set2_extras)),
            _build_set(
                "fm-set-3",
                "Set 3",
                "home",
                "home",
                _plan_set(15, 13, set3_extras),
                changes=set3_changes,
            ),
        ],
        "filters": [
            {"name": "Home rotation 4", "criteria": {"rotationTeam": "home", "rotation": 4}}
        ],
    }
