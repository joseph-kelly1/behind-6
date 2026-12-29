"""The server must refuse any project that web/src/schema.ts cannot load."""

import pytest

from fixtures.sample import sample_project
from server.validate import validate_project

SOURCE = {
    "pixel": [480, 300], "time": 2.2, "pointType": "floor", "from": "videoClick",
    "calibrationId": "cal-1", "calibrationVersion": 1, "review": "placed",
}
CALIBRATION = {
    "id": "cal-1", "start": 0, "corners": [[50, 475], [910, 475], [700, 130], [260, 130]],
    "width": 960, "height": 540, "version": 1,
}


def project():
    body = sample_project({"set-1": "vid_sample", "set-2": "vid_sample"})
    body["sets"][0]["calibrations"] = [dict(CALIBRATION)]
    body["sets"][0]["rallies"][0]["contacts"][0]["originSource"] = dict(SOURCE)
    return body


def set_of(body):
    return body["sets"][0]


def rally(body):
    return set_of(body)["rallies"][0]


def contact(body):
    return rally(body)["contacts"][0]


def source(body):
    return contact(body)["originSource"]


def calibration(body):
    return set_of(body)["calibrations"][0]


def change(**fields):
    return lambda body: set_of(body).update(changes=[{"id": "x", "rallyId": "r1", "kind": "adjustment", **fields}])


def put(where, **fields):
    return lambda body: where(body).update(fields)


def drop(where, key):
    return lambda body: where(body).pop(key)


NAN, INF, HUGE = float("nan"), float("inf"), 10**400

BAD = {
    "source without pixel": drop(source, "pixel"),
    "source without calibrationId": drop(source, "calibrationId"),
    "source without calibrationVersion": drop(source, "calibrationVersion"),
    "keptFor text": put(source, keptFor="cal-1"),
    "keptFor without version": put(source, keptFor={"id": "cal-1"}),
    "keptFor numeric id": put(source, keptFor={"id": 1, "version": 1}),
    "keptFor boolean version": put(source, keptFor={"id": "a", "version": True}),
    "source boolean version": put(source, calibrationVersion=True),
    "source list pointType": put(source, pointType=[]),
    "source list from": put(source, **{"from": {}}),
    "source list review": put(source, review=[]),
    "check point with text estimate": put(calibration, checks=[{"pixel": [1, 2], "court": {"x": 0, "y": 9, "estimated": "no"}}]),
    "calibration huge start": put(calibration, start=HUGE),
    "boolean project version": lambda b: b.update(version=True),
    "boolean revision": lambda b: b.update(revision=True),
    "set without videoId": drop(set_of, "videoId"),
    "boolean duration": put(set_of, duration=True),
    "NaN fps": put(set_of, fps=NAN),
    "boolean rotation": put(set_of, homeRotation=True),
    "boolean setter": put(set_of, homeSetters=[True]),
    "list near": put(set_of, near=[]),
    "boolean rally start": put(rally, start=True),
    "infinite rally end": put(rally, end=INF),
    "rally without winner": drop(rally, "winner"),
    "list winner": put(rally, winner=[]),
    "boolean contact time": put(contact, time=False),
    "huge contact time": put(contact, time=HUGE),
    "list team": put(contact, team=[]),
    "list skill": put(contact, skill=[]),
    "list blockCredit": put(contact, blockCredit=[]),
    "contact without playerId": drop(contact, "playerId"),
    "contact without origin": drop(contact, "origin"),
    "contact without end": drop(contact, "end"),
    "contact without nextId": drop(contact, "nextId"),
    "boolean point": put(contact, origin={"x": True, "y": 1}),
    "NaN point": put(contact, end={"x": NAN, "y": 1}),
    "NaN in an extra field": put(contact, extra={"deep": [NAN]}),
    "infinity in a filter": lambda b: b["filters"].append({"name": "f", "criteria": {"min": INF}}),
    "half a surrogate pair": lambda b: b.update(name="\ud800"),
    "list change kind": change(kind=[]),
    "list change team": change(team=[]),
    "boolean change slot": change(slot=True),
    "boolean change delta": change(delta=True),
    "boolean change score": change(homeScore=False),
}


@pytest.mark.parametrize("spoil", BAD.values(), ids=BAD.keys())
def test_a_body_the_web_cannot_load_is_refused(spoil):
    body = project()
    validate_project(body)
    spoil(body)
    with pytest.raises(ValueError):
        validate_project(body)
