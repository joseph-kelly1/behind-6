"""Build the seed project. Video IDs are filled in after sample clips exist."""

from __future__ import annotations


def _player(pid: str, name: str, number: str) -> dict:
    return {"id": pid, "name": name, "number": number}


def _contact(
    cid: str,
    time: float,
    team: str,
    player_id: str | None,
    skill: str,
    outcome: str,
    *,
    grade: str = "",
    phase: str = "",
    origin: dict | None = None,
    end: dict | None = None,
    next_id: str | None = None,
) -> dict:
    return {
        "id": cid,
        "time": time,
        "team": team,
        "playerId": player_id,
        "skill": skill,
        "outcome": outcome,
        "grade": grade,
        "phase": phase,
        "origin": origin,
        "end": end,
        "nextId": next_id,
    }


def _xy(x: float, y: float) -> dict:
    return {"x": x, "y": y}


HOME_PLAYERS = [
    _player("h1", "Maya Chen", "1"),
    _player("h2", "Riley Okonkwo", "4"),
    _player("h3", "Samir Patel", "7"),
    _player("h4", "Jordan Hale", "9"),
    _player("h5", "Avery Brooks", "11"),
    _player("h6", "Quinn Adler", "12"),
    _player("h7", "Casey Nguyen", "15"),
]

AWAY_PLAYERS = [
    _player("a1", "Elena Voss", "2"),
    _player("a2", "Priya Shah", "3"),
    _player("a3", "Noah Berg", "5"),
    _player("a4", "Luis Romero", "6"),
    _player("a5", "Hannah Cole", "8"),
    _player("a6", "Owen Blake", "10"),
    _player("a7", "Mina Park", "14"),
]


def sample_project(video_ids: dict[str, str | None] | None = None) -> dict:
    video_ids = video_ids or {}
    set1_rallies = [
        {
            "id": "r1",
            "start": 2.0,
            "end": 5.4,
            "winner": "home",
            "confirmed": True,
            "contacts": [
                _contact("c1", 2.2, "home", "h1", "serve", "play", phase="serve", origin=_xy(4.5, 0.4), end=_xy(4.2, 14.8)),
                _contact("c2", 3.1, "away", "a2", "reception", "play", grade="2", phase="reception", origin=_xy(4.2, 14.8), end=_xy(6.0, 12.5)),
                _contact("c3", 3.8, "away", "a5", "set", "play", phase="reception", origin=_xy(6.0, 12.5), end=_xy(7.4, 11.2)),
                _contact("c4", 4.8, "away", "a3", "attack", "error", phase="reception", origin=_xy(7.4, 11.2), end=_xy(8.8, -0.6)),
            ],
        },
        {
            "id": "r2",
            "start": 8.0,
            "end": 11.4,
            "winner": "home",
            "confirmed": True,
            "contacts": [
                _contact("c5", 8.2, "home", "h1", "serve", "play", phase="serve", origin=_xy(4.4, 0.3), end=_xy(3.8, 15.1)),
                _contact("c6", 9.0, "away", "a6", "reception", "play", grade="3", phase="reception", origin=_xy(3.8, 15.1), end=_xy(5.1, 12.0)),
                _contact("c7", 9.7, "away", "a5", "set", "play", phase="reception", origin=_xy(5.1, 12.0), end=_xy(2.2, 10.4)),
                _contact("c8", 10.4, "away", "a1", "attack", "play", phase="reception", origin=_xy(2.2, 10.4), end=_xy(2.0, 8.6), next_id="c9"),
                _contact("c9", 10.8, "home", "h4", "block", "kill", phase="reception", origin=_xy(2.0, 8.6), end=_xy(2.4, 10.8)),
            ],
        },
        {
            "id": "r3",
            "start": 14.0,
            "end": 17.4,
            "winner": "home",
            "confirmed": True,
            "contacts": [
                _contact("c10", 14.15, "home", "h1", "serve", "play", phase="serve", origin=_xy(4.6, 0.4), end=_xy(5.5, 14.4)),
                _contact("c11", 14.7, "away", "a2", "reception", "play", grade="2", phase="reception", origin=_xy(5.5, 14.4), end=_xy(4.8, 12.2)),
                _contact("c12", 15.15, "away", "a5", "set", "play", phase="reception", origin=_xy(4.8, 12.2), end=_xy(7.0, 10.8)),
                _contact("c13", 15.6, "away", "a4", "attack", "play", phase="reception", origin=_xy(7.0, 10.8), end=_xy(6.4, 4.2), next_id="c14"),
                _contact("c14", 16.05, "home", "h6", "dig", "dig", phase="transition", origin=_xy(6.4, 4.2), end=_xy(4.9, 6.0), next_id="c15"),
                _contact("c15", 16.5, "home", "h3", "set", "play", phase="transition", origin=_xy(4.9, 6.0), end=_xy(2.4, 7.4)),
                _contact("c16", 17.05, "home", "h2", "attack", "kill", phase="transition", origin=_xy(2.4, 7.4), end=_xy(1.6, 16.2)),
            ],
        },
        {
            "id": "r4",
            "start": 20.0,
            "end": 23.4,
            "winner": "home",
            "confirmed": True,
            "contacts": [
                _contact("c17", 20.2, "home", "h1", "serve", "play", phase="serve", origin=_xy(4.5, 0.5), end=_xy(6.2, 15.0)),
                _contact("c18", 20.8, "away", "a6", "reception", "play", grade="1", phase="reception", origin=_xy(6.2, 15.0), end=_xy(5.0, 13.4)),
                _contact("c19", 21.5, "away", "a5", "set", "play", phase="reception", origin=_xy(5.0, 13.4), end=_xy(3.1, 11.0)),
                _contact("c20", 22.4, "home", None, "block", "kill", phase="reception", origin=_xy(3.2, 9.2), end=_xy(3.4, 11.6)),
            ],
        },
        {
            "id": "r5",
            "start": 26.0,
            "end": 29.4,
            "winner": "home",
            "confirmed": True,
            "contacts": [
                _contact("c21", 26.2, "home", "h1", "serve", "ace", phase="serve", origin=_xy(4.5, 0.4), end=_xy(1.2, 16.8)),
            ],
        },
        {
            "id": "r6",
            "start": 32.0,
            "end": 35.4,
            "winner": "away",
            "confirmed": True,
            "contacts": [
                _contact("c22", 32.2, "home", "h1", "serve", "error", phase="serve", origin=_xy(4.4, 0.4), end=_xy(4.8, 8.2)),
            ],
        },
        {
            "id": "r7",
            "start": 38.0,
            "end": 41.4,
            "winner": "home",
            "confirmed": True,
            "contacts": [
                _contact("c23", 38.15, "away", "a4", "serve", "play", phase="serve", origin=_xy(4.6, 17.6), end=_xy(5.0, 3.2)),
                _contact("c24", 38.7, "home", "h6", "reception", "play", grade="3", phase="reception", origin=_xy(5.0, 3.2), end=_xy(4.4, 6.1)),
                _contact("c25", 39.3, "home", "h3", "set", "play", phase="reception", origin=_xy(4.4, 6.1), end=_xy(7.2, 7.6)),
                _contact("c26", 40.4, "home", "h5", "attack", "kill", phase="reception", origin=_xy(7.2, 7.6), end=_xy(8.1, 15.4)),
            ],
        },
        {
            "id": "r8",
            "start": 44.0,
            "end": 47.4,
            "winner": "replay",
            "confirmed": True,
            "contacts": [
                _contact("c27", 44.2, "home", "h2", "serve", "play", phase="serve", origin=_xy(4.5, 0.4), end=_xy(4.0, 14.0)),
            ],
        },
        {
            "id": "r9",
            "start": 50.0,
            "end": 53.4,
            "winner": "home",
            "confirmed": True,
            "contacts": [
                _contact("c28", 50.15, "home", "h2", "serve", "play", phase="serve", origin=_xy(4.5, 0.4), end=_xy(3.3, 15.2)),
                _contact("c29", 50.6, "away", "a2", "reception", "play", grade="2", phase="reception", origin=_xy(3.3, 15.2), end=_xy(5.4, 12.8)),
                _contact("c30", 51.05, "away", "a5", "set", "play", phase="reception", origin=_xy(5.4, 12.8), end=_xy(1.8, 10.6)),
                _contact("c31", 51.5, "away", "a1", "attack", "play", phase="reception", origin=_xy(1.8, 10.6), end=_xy(2.5, 5.0), next_id="c32"),
                _contact("c32", 51.95, "home", "h7", "dig", "dig", phase="transition", origin=_xy(2.5, 5.0), end=_xy(4.6, 6.4), next_id="c33"),
                _contact("c33", 52.4, "home", "h3", "set", "play", phase="transition", origin=_xy(4.6, 6.4), end=_xy(6.8, 7.2)),
                _contact("c34", 52.95, "home", "h2", "attack", "kill", phase="transition", origin=_xy(6.8, 7.2), end=_xy(7.5, 16.6)),
            ],
        },
        {
            "id": "r10",
            "start": 56.0,
            "end": 59.4,
            "winner": "away",
            "confirmed": True,
            "contacts": [
                _contact("c35", 56.15, "home", "h2", "serve", "play", phase="serve", origin=_xy(4.4, 0.3), end=_xy(6.6, 14.6)),
                _contact("c36", 56.7, "away", "a6", "reception", "play", grade="3", phase="reception", origin=_xy(6.6, 14.6), end=_xy(4.9, 12.1)),
                _contact("c37", 57.3, "away", "a5", "set", "play", phase="reception", origin=_xy(4.9, 12.1), end=_xy(7.3, 10.5)),
                _contact("c38", 58.4, "away", "a3", "attack", "kill", phase="reception", origin=_xy(7.3, 10.5), end=_xy(6.0, 2.1)),
            ],
        },
    ]

    home_lineup = ["h1", "h2", "h3", "h4", "h5", "h6"]
    away_lineup = ["a1", "a2", "a3", "a4", "a5", "a6"]

    return {
        "version": 1,
        "revision": 1,
        "name": "Harbor vs Lakeside sample",
        "home": {"name": "Harbor Club", "players": HOME_PLAYERS},
        "away": {"name": "Lakeside", "players": AWAY_PLAYERS},
        "sets": [
            {
                "id": "set-1",
                "name": "Set 1",
                "videoId": video_ids.get("set-1"),
                "duration": 60.0,
                "fps": 30.0,
                "near": "home",
                "firstServer": "home",
                "homeLineup": home_lineup,
                "awayLineup": away_lineup,
                "homeRotation": 1,
                "awayRotation": 1,
                "complete": False,
                "rallies": set1_rallies,
            },
            {
                "id": "set-2",
                "name": "Set 2",
                "videoId": video_ids.get("set-2"),
                "duration": 60.0,
                "fps": 30.0,
                "near": "away",
                "firstServer": "away",
                "homeLineup": home_lineup,
                "awayLineup": away_lineup,
                "homeRotation": 1,
                "awayRotation": 1,
                "complete": False,
                "rallies": [],
            },
        ],
        "filters": [
            {
                "name": "Home attacks",
                "criteria": {"team": "home", "skill": "attack"},
            }
        ],
    }
