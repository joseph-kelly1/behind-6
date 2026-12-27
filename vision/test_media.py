import cv2
import numpy as np
import pytest

from vision.media import calibrate


CORNERS = [[100.0, 950.0], [1720.0, 950.0], [1250.0, 240.0], [570.0, 240.0]]


def _image_of(court_xy):
    model = np.float32([[0.0, 0.0], [0.0, 9.0], [18.0, 9.0], [18.0, 0.0]])
    image = np.float32(CORNERS)
    homography = cv2.getPerspectiveTransform(model, image)
    pts = np.float32(court_xy).reshape(-1, 1, 2)
    mapped = cv2.perspectiveTransform(pts, homography).reshape(-1, 2)
    return mapped


def test_calibrate_maps_court_corners_and_net():
    corners_court = [[0.0, 0.0], [0.0, 9.0], [18.0, 9.0], [18.0, 0.0]]
    expected_app = [
        {"x": 0.0, "y": 0.0},
        {"x": 9.0, "y": 0.0},
        {"x": 9.0, "y": 18.0},
        {"x": 0.0, "y": 18.0},
    ]
    pixels = _image_of(corners_court)
    for pixel, want in zip(pixels, expected_app):
        got = calibrate(CORNERS, pixel.tolist())
        assert got["x"] == pytest.approx(want["x"], abs=1e-3)
        assert got["y"] == pytest.approx(want["y"], abs=1e-3)

    net = calibrate(CORNERS, _image_of([[9.0, 4.5]])[0].tolist())
    assert net["x"] == pytest.approx(4.5, abs=1e-3)
    assert net["y"] == pytest.approx(9.0, abs=1e-3)


def test_calibrate_round_trip_known_floor_points():
    samples = [[0.0, 0.0], [9.0, 4.5], [18.0, 9.0], [16.0, 7.5]]
    pixels = _image_of(samples)
    for court_pt, pixel in zip(samples, pixels):
        got = calibrate(CORNERS, pixel.tolist())
        assert got["x"] == pytest.approx(court_pt[1], abs=1e-3)
        assert got["y"] == pytest.approx(court_pt[0], abs=1e-3)
