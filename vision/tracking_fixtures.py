"""Invented observations with separate human labels for evaluation."""


def fixtures() -> list[dict]:
    return [
        {
            "id": "fictional-clean",
            "players": [{"id": "p1", "name": "Ari", "number": "7"}, {"id": "p2", "name": "Bea", "number": "12"}],
            "lineup": [{"id": "p1", "jersey": "7"}, {"id": "p2", "jersey": "12"}],
            "frames": [
                {"time": 1.0, "detections": [{"box": [90, 90, 110, 110], "jersey": "7", "jerseyConfidence": .7, "truthPlayerId": "p1"}, {"box": [290, 90, 310, 110], "jersey": "12", "jerseyConfidence": .8, "truthPlayerId": "p2"}]},
                {"time": 1.1, "detections": [{"box": [92, 90, 112, 110], "jersey": "7", "jerseyConfidence": .9, "truthPlayerId": "p1"}, {"box": [292, 90, 312, 110], "jersey": "12", "jerseyConfidence": .8, "truthPlayerId": "p2"}]},
                {"time": 1.2, "detections": [{"box": [94, 90, 114, 110], "jersey": "7", "jerseyConfidence": .8, "truthPlayerId": "p1"}, {"box": [294, 90, 314, 110], "jersey": "12", "jerseyConfidence": .9, "truthPlayerId": "p2"}]},
            ],
            "events": [
                {"id": "e1", "time": 1.0, "ball": [100, 100], "cue": "ball_contact", "candidateSkill": "attack"},
                {"id": "e2", "time": 1.2, "ball": [300, 100], "cue": "near_ball", "candidateSkill": "dig"},
                {"id": "e3", "time": 1.2, "ball": [500, 500], "cue": "ball_contact", "candidateSkill": "set"},
            ],
            "labels": [{"eventId": "e1", "skill": "attack", "playerId": "p1"}, {"eventId": "e2", "skill": "dig", "playerId": "p2"}, {"eventId": "e4", "skill": "block", "playerId": "p2"}],
        },
        {
            "id": "fictional-obstruction",
            "players": [{"id": "p3", "name": "Cal", "number": "4"}],
            "lineup": [{"id": "p3", "jersey": "4"}],
            "frames": [
                {"time": 2.0, "detections": [{"box": [190, 190, 210, 210], "jersey": "4", "jerseyConfidence": .55, "truthPlayerId": "p3"}]},
                {"time": 2.1, "detections": []},
                {"time": 2.2, "detections": [{"box": [194, 190, 214, 210], "jersey": "9", "jerseyConfidence": .95, "truthPlayerId": "p3"}]},
            ],
            "events": [{"id": "e5", "time": 2.2, "ball": [204, 200], "cue": "serve_motion", "candidateSkill": "serve"}],
            "labels": [{"eventId": "e5", "skill": "serve", "playerId": "p3"}],
        },
    ]
