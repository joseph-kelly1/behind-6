from vision.tracking import evaluate, track_players


def test_skill_without_labels_has_no_precision_and_no_false_positives():
    fixture = {"labels": [{"eventId": "e1", "skill": "serve", "playerId": "p1"}]}
    suggestions = [
        {"eventId": "e9", "skill": "attack", "playerId": "p2"},
        {"eventId": "e1", "skill": "serve", "playerId": "p1"},
        {"eventId": "e2", "skill": "serve", "playerId": "p3"},
    ]
    result = evaluate(fixture, suggestions)
    assert result["attack"] == {
        "suggested": 1, "truePositive": 0, "falsePositive": 0, "labeledEvents": 0,
        "precision": None, "coverage": None, "misses": 0,
    }
    assert result["serve"] == {
        "suggested": 2, "truePositive": 1, "falsePositive": 1, "labeledEvents": 1,
        "precision": 0.5, "coverage": 1.0, "misses": 0,
    }


def test_a_blank_jersey_never_matches_a_lineup_player_or_a_reading():
    fixture = {
        "frames": [{"time": 0, "detections": [
            {"box": [0, 0, 20, 20], "jersey": "", "jerseyConfidence": 0.9},
            {"box": [100, 0, 120, 20], "jersey": "7", "jerseyConfidence": 0.9},
        ]}],
        "lineup": [{"id": "p1", "jersey": ""}, {"id": "p2", "jersey": "7"}],
    }
    blank, numbered = track_players(fixture)["tracks"]
    assert blank["jersey"] is None and blank["playerId"] is None and blank["jerseyEvidence"] == {}
    assert numbered["jersey"] == "7" and numbered["playerId"] == "p2"
