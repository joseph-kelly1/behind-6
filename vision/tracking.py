"""Small, local tracking and evaluation helpers for reviewed observations."""

from __future__ import annotations

from collections import Counter
from math import hypot, isclose, isfinite

SKILLS = ("attack", "serve", "reception", "set", "dig", "block")


def normalize_fixture(body: dict) -> dict:
    if not isinstance(body, dict):
        raise ValueError("fixture must be an object")
    frames = body.get("frames")
    if not isinstance(frames, list) or not frames:
        raise ValueError("frames must be a non-empty list")
    players = body.get("players", [])
    lineup = body.get("lineup", [])
    if not isinstance(players, list) or not isinstance(lineup, list):
        raise ValueError("players and lineup must be lists")
    clean_frames = []
    for frame_i, frame in enumerate(frames):
        if not isinstance(frame, dict) or not isinstance(frame.get("detections", []), list):
            raise ValueError(f"frames[{frame_i}] must contain detections")
        detections = []
        for det in frame.get("detections", []):
            if not isinstance(det, dict):
                raise ValueError("detections must be objects")
            box = det.get("box")
            if not isinstance(box, list) or len(box) != 4:
                raise ValueError("each detection needs a four-number box")
            try:
                x1, y1, x2, y2 = [float(value) for value in box]
                jersey_confidence = float(det.get("jerseyConfidence", 0))
            except (TypeError, ValueError) as exc:
                raise ValueError("boxes and jersey confidence must be numbers") from exc
            if not all(isfinite(value) for value in (x1, y1, x2, y2, jersey_confidence)) or not 0 <= jersey_confidence <= 1:
                raise ValueError("coordinates must be finite and confidence must be between 0 and 1")
            if x2 < x1 or y2 < y1:
                raise ValueError("detection boxes must have non-negative size")
            detections.append({
                "box": [x1, y1, x2, y2],
                "jersey": det.get("jersey"),
                "jerseyConfidence": jersey_confidence,
                "truthPlayerId": det.get("truthPlayerId"),
            })
        try:
            frame_time = float(frame.get("time", frame_i))
        except (TypeError, ValueError) as exc:
            raise ValueError("frame time must be a number") from exc
        if not isfinite(frame_time):
            raise ValueError("frame time must be finite")
        clean_frames.append({"time": frame_time, "detections": detections})
    events = body.get("events", [])
    labels = body.get("labels", [])
    if not isinstance(events, list) or not isinstance(labels, list):
        raise ValueError("events and labels must be lists")
    for item in players + lineup:
        if not isinstance(item, dict):
            raise ValueError("players and lineup entries must be objects")
    for event in events:
        if not isinstance(event, dict):
            raise ValueError("events entries must be objects")
        if event.get("time") is not None:
            try:
                event_time = float(event["time"])
            except (TypeError, ValueError) as exc:
                raise ValueError("event time must be a number") from exc
            if not isfinite(event_time):
                raise ValueError("event time must be finite")
            event["time"] = event_time
        if event.get("ball") is not None:
            if not isinstance(event["ball"], list) or len(event["ball"]) != 2:
                raise ValueError("event ball must be a two-number point")
            try:
                point = [float(value) for value in event["ball"]]
            except (TypeError, ValueError) as exc:
                raise ValueError("event ball coordinates must be numbers") from exc
            if not all(isfinite(value) for value in point):
                raise ValueError("event ball coordinates must be finite")
            event["ball"] = point
        if event.get("radius") is not None:
            try:
                radius = float(event["radius"])
            except (TypeError, ValueError) as exc:
                raise ValueError("event radius must be a number") from exc
            if not isfinite(radius) or radius <= 0:
                raise ValueError("event radius must be finite and positive")
            event["radius"] = radius
    for label in labels:
        if not isinstance(label, dict) or label.get("skill") not in SKILLS:
            raise ValueError("labels entries need a supported skill")
    event_ids = [event.get("id") for event in events]
    label_ids = [label.get("eventId") for label in labels]
    if any(not isinstance(item, str) or not item for item in event_ids + label_ids):
        raise ValueError("event and label ids must be non-empty strings")
    if len(event_ids) != len(set(event_ids)) or len(label_ids) != len(set(label_ids)):
        raise ValueError("event and label ids must be unique")
    return {"players": players, "lineup": lineup, "frames": clean_frames, "events": events, "labels": labels}


def _center(box):
    return ((box[0] + box[2]) / 2, (box[1] + box[3]) / 2)


def _has_jersey(value) -> bool:
    """A blank jersey is a plain shirt. It never matches a reading or a lineup entry."""
    return value is not None and str(value).strip() != ""


def track_players(fixture: dict, max_distance: float = 110.0, jersey_enabled: bool = True) -> dict:
    """Greedy nearest-neighbor association with short-lived tracks and jersey voting."""
    active: dict[int, dict] = {}
    last_seen: dict[int, dict] = {}
    tracks: dict[int, dict] = {}
    next_id = 1
    resets = []
    lineup_numbers = {str(item.get("jersey")) for item in fixture["lineup"] if item.get("jersey") is not None}
    for frame_index, frame in enumerate(fixture["frames"]):
        candidates = []
        for detection_index, detection in enumerate(frame["detections"]):
            cx, cy = _center(detection["box"])
            for track_id, prior in active.items():
                if prior["frame"] == frame_index - 1:
                    distance = hypot(cx - prior["center"][0], cy - prior["center"][1])
                    if distance <= max_distance:
                        candidates.append((distance, detection_index, track_id))
        assignments = {}
        used_tracks = set()
        for _, detection_index, track_id in sorted(candidates):
            if detection_index not in assignments and track_id not in used_tracks:
                assignments[detection_index] = track_id
                used_tracks.add(track_id)
        new_active = {}
        for detection_index, detection in enumerate(frame["detections"]):
            track_id = assignments.get(detection_index)
            if track_id is None:
                track_id = next_id
                next_id += 1
                tracks[track_id] = {"id": track_id, "observations": [], "votes": Counter(), "truth": Counter()}
            cx, cy = _center(detection["box"])
            if track_id not in assignments.values():
                for old_id, prior in last_seen.items():
                    if prior["frame"] < frame_index - 1 and hypot(cx - prior["center"][0], cy - prior["center"][1]) <= max_distance:
                        resets.append({"frame": frame_index, "previousTrackId": old_id, "newTrackId": track_id,
                                       "reason": "observation_gap"})
                        break
            track = tracks[track_id]
            track["observations"].append({"frame": frame_index, "time": frame["time"], "center": [cx, cy]})
            jersey = detection.get("jersey") if jersey_enabled else None
            if _has_jersey(jersey) and detection.get("jerseyConfidence", 0) >= 0.35:
                track["votes"][str(jersey)] += detection.get("jerseyConfidence", 0)
            if detection.get("truthPlayerId") is not None:
                track["truth"][str(detection["truthPlayerId"])] += 1
            new_active[track_id] = {"frame": frame_index, "center": (cx, cy)}
            last_seen[track_id] = new_active[track_id]
        active = new_active
    jersey_members: dict[str, list] = {}
    for item in fixture["lineup"]:
        if _has_jersey(item.get("jersey")):
            jersey_members.setdefault(str(item["jersey"]), []).append(item.get("id"))
    lineup_by_jersey = {jersey: member_ids[0] for jersey, member_ids in jersey_members.items() if len(member_ids) == 1}
    lineup_numbers = set(lineup_by_jersey)
    result = []
    for track in tracks.values():
        ranked_votes = track["votes"].most_common()
        jersey = ranked_votes[0][0] if ranked_votes else None
        if len(ranked_votes) > 1 and isclose(ranked_votes[0][1], ranked_votes[1][1], rel_tol=1e-9, abs_tol=1e-9):
            jersey = None
        if jersey not in lineup_numbers:
            jersey = None
        result.append({
            "id": track["id"],
            "frames": [item["frame"] for item in track["observations"]],
            "jersey": jersey,
            "playerId": lineup_by_jersey.get(jersey),
            "jerseyEvidence": dict(track["votes"]),
            "observations": track["observations"],
            "truthPlayerId": track["truth"].most_common(1)[0][0] if track["truth"] else None,
        })
    return {"tracks": result, "resets": resets}


def suggest_skills(fixture: dict, tracking: dict) -> list[dict]:
    suggestions = []
    for event in fixture["events"]:
        skill = event.get("candidateSkill")
        skill = {"serve_motion": "serve", "attack_contact": "attack", "block_touch": "block",
                 "set_release": "set", "reception_contact": "reception", "dig_contact": "dig"}.get(event.get("cue"), event.get("candidateSkill"))
        if skill not in SKILLS or event.get("cue") not in {"ball_contact", "serve_motion", "near_ball", "attack_contact", "block_touch", "set_release", "reception_contact", "dig_contact"} or event.get("ball") is None:
            continue
        candidates = []
        for track in tracking["tracks"]:
            for observation in track["observations"]:
                if abs(observation["time"] - event.get("time", observation["time"])) <= 0.2:
                    distance = hypot(observation["center"][0] - event["ball"][0], observation["center"][1] - event["ball"][1])
                    candidates.append((distance, track))
        if not candidates:
            continue
        distance, nearest = min(candidates, key=lambda item: item[0])
        if distance > float(event.get("radius", 85)) or nearest.get("playerId") is None:
            continue
        suggestions.append({"eventId": event.get("id"), "skill": skill, "playerId": nearest["playerId"],
                            "trackId": nearest["id"], "time": event.get("time"), "confidence": min(1.0, max(0.0, 1 - distance / max(float(event.get("radius", 85)), 1))),
                            "status": "provisional"})
    return suggestions


def evaluate(fixture: dict, suggestions: list[dict], enabled: bool = True) -> dict:
    labels = fixture.get("labels", [])
    result = {}
    for skill in SKILLS:
        truth = {str(event.get("eventId")): event for event in labels if event.get("skill") == skill}
        offered = [item for item in suggestions if item["skill"] == skill]
        if not enabled:
            result[skill] = {"suggested": 0, "truePositive": 0, "falsePositive": 0,
                             "labeledEvents": len(truth), "precision": None, "coverage": None, "misses": 0}
            continue
        tp = sum(1 for item in offered if str(item.get("eventId")) in truth and item.get("playerId") == truth[str(item.get("eventId"))].get("playerId"))
        fn = sum(1 for event_id, event in truth.items() if not any(item.get("eventId") == event.get("eventId") and item.get("playerId") == event.get("playerId") for item in offered))
        fp = len(offered) - tp if truth else 0
        result[skill] = {"suggested": len(offered), "truePositive": tp, "falsePositive": fp,
                         "labeledEvents": len(truth), "precision": tp / len(offered) if truth and offered else None,
                         "coverage": tp / len(truth) if truth else None, "misses": fn}
    return result


def evaluate_identity(tracks: list[dict]) -> dict:
    labeled = [track for track in tracks if track.get("truthPlayerId") is not None]
    identified = [track for track in labeled if track.get("playerId") is not None]
    true_positive = sum(track["playerId"] == track["truthPlayerId"] for track in identified)
    false_positive = len(identified) - true_positive
    return {"labeledTracks": len(labeled), "identified": len(identified), "truePositive": true_positive,
            "falsePositive": false_positive, "precision": true_positive / len(identified) if identified else None,
            "coverage": true_positive / len(labeled) if labeled else None,
            "misses": len(labeled) - true_positive}


def analyze(body: dict, switches: dict | None = None) -> dict:
    fixture = normalize_fixture(body)
    switches = switches or {"playerTracking": True, "jerseyReading": True, "skillSuggestions": True}
    tracking = track_players(fixture, jersey_enabled=switches.get("jerseyReading", False)) if switches.get("playerTracking") else {"tracks": [], "resets": []}
    suggestions = suggest_skills(fixture, tracking) if switches.get("skillSuggestions") and switches.get("playerTracking") else []
    identity_evaluation = evaluate_identity(tracking["tracks"])
    tracks = [{key: value for key, value in track.items() if key != "truthPlayerId"} for track in tracking["tracks"]]
    return {"tracks": tracks, "resets": tracking["resets"], "identityEvaluation": identity_evaluation,
            "suggestions": suggestions, "evaluation": {"perSkill": evaluate(fixture, suggestions, bool(switches.get("skillSuggestions") and switches.get("playerTracking")))},
            "reviewOnly": True}
