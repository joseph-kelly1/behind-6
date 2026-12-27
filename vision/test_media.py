from fractions import Fraction
from pathlib import Path

import av
import cv2
import numpy as np
import pytest

from vision.media import SAMPLE_WINDOWS, _ball_position, calibrate, make_sample, prepare, render, suggest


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


def _decode_video(path):
    frames = []
    times = []
    with av.open(str(path)) as container:
        origin = 0.0
        stream = container.streams.video[0]
        if stream.start_time is not None:
            origin = float(stream.start_time * stream.time_base)
        for frame in container.decode(video=0):
            frames.append(frame.to_ndarray(format="bgr24"))
            times.append(float(frame.pts * frame.time_base) - origin if frame.pts is not None else 0.0)
        has_audio = bool(container.streams.audio)
    audio_samples = 0
    if has_audio:
        with av.open(str(path)) as container:
            for frame in container.decode(audio=0):
                audio_samples += frame.samples
    return frames, times, audio_samples


def _write_vfr_clip(path, pts_ms, with_audio=True):
    path = Path(path)
    with av.open(str(path), mode="w") as output:
        video = output.add_stream("libx264", rate=25)
        video.codec_context.width = 320
        video.codec_context.height = 240
        video.codec_context.pix_fmt = "yuv420p"
        video.codec_context.time_base = Fraction(1, 1000)
        video.time_base = Fraction(1, 1000)
        video.codec_context.options = {"crf": "18", "preset": "veryfast"}
        sound = None
        if with_audio:
            sound = output.add_stream("aac", rate=16000)
            sound.codec_context.layout = "mono"
        for index, pts in enumerate(pts_ms):
            image = np.zeros((240, 320, 3), dtype=np.uint8)
            image[:, :] = (20 + (index * 15) % 200, 80, 180)
            cv2.putText(image, f"{pts}", (20, 120), cv2.FONT_HERSHEY_SIMPLEX, 1.2, (255, 255, 255), 2)
            frame = av.VideoFrame.from_ndarray(image, format="bgr24")
            frame.pts = int(pts)
            frame.time_base = Fraction(1, 1000)
            for packet in video.encode(frame):
                output.mux(packet)
        for packet in video.encode():
            output.mux(packet)
        if sound is not None:
            duration = (pts_ms[-1] + 80) / 1000
            total = int(duration * 16000)
            samples = (0.2 * np.sin(2 * np.pi * 440 * np.arange(total) / 16000)).astype(np.float32)
            hop = 1024
            audio_pts = 0
            for start in range(0, total, hop):
                chunk = samples[start : start + hop]
                if len(chunk) < hop:
                    chunk = np.pad(chunk, (0, hop - len(chunk)))
                frame = av.AudioFrame.from_ndarray(chunk.reshape(1, -1), format="flt", layout="mono")
                frame.sample_rate = 16000
                frame.pts = audio_pts
                audio_pts += hop
                for packet in sound.encode(frame):
                    output.mux(packet)
            for packet in sound.encode():
                output.mux(packet)
    return path


def test_make_sample_writes_playable_sixty_second_clip(tmp_path):
    path = tmp_path / "sample.mp4"
    make_sample(path)
    frames, times, audio_samples = _decode_video(path)
    assert path.is_file() and path.stat().st_size > 1000
    assert len(frames) >= 60 * 25
    assert times[-1] >= 58.5
    assert audio_samples > 16000
    first, mid, last = frames[0], frames[len(frames) // 2], frames[-1]
    assert first.shape[0] >= 240 and first.shape[1] >= 320
    clock = (slice(510, 536), slice(16, 140))
    assert np.mean(np.abs(frames[30][clock].astype(np.int16) - frames[300][clock].astype(np.int16))) > 1.0

    def ball_pixels(frame, seconds):
        position = _ball_position(seconds)
        if position is None:
            return 0
        x, y = position
        patch = frame[max(0, y - 16) : y + 16, max(0, x - 16) : x + 16]
        return int(np.count_nonzero(np.all(patch >= 220, axis=2)))

    rally_hits = 0
    for start, _end in SAMPLE_WINDOWS:
        rally_t = start + 1.0
        dead_t = start - 0.6
        if ball_pixels(frames[int(rally_t * 30)], rally_t) > ball_pixels(frames[int(dead_t * 30)], rally_t) + 20:
            rally_hits += 1
    assert rally_hits == 10
    rally_frame = frames[int(3.0 * 30)]
    dead_frame = frames[int(6.5 * 30)]
    rally_ball = _ball_position(3.0)
    patch = (
        slice(rally_ball[1] - 16, rally_ball[1] + 16),
        slice(rally_ball[0] - 16, rally_ball[0] + 16),
    )
    assert np.mean(np.abs(rally_frame[patch].astype(np.int16) - dead_frame[patch].astype(np.int16))) > 8.0
    assert np.mean(np.abs(first[clock].astype(np.int16) - last[clock].astype(np.int16))) > 1.0


def test_prepare_preserves_vfr_times_and_audio(tmp_path):
    pts_ms = [0, 40, 100, 140, 220, 260, 340, 500]
    source = _write_vfr_clip(tmp_path / "vfr.mp4", pts_ms, with_audio=True)
    playback = tmp_path / "playback.mp4"
    info = prepare(source, playback)
    source_frames, source_times, source_audio = _decode_video(source)
    play_frames, play_times, play_audio = _decode_video(playback)
    assert len(info["times"]) == len(source_frames)
    assert info["duration"] > 0.4
    assert info["fps"] > 0
    np.testing.assert_allclose(info["times"], source_times, atol=0.002)
    assert len(play_frames) == len(source_frames)
    np.testing.assert_allclose(play_times, info["times"], atol=0.003)
    deltas = np.diff(info["times"])
    assert np.max(deltas) - np.min(deltas) > 0.03
    assert source_audio > 0
    assert play_audio > 0
    with av.open(str(playback)) as container:
        assert container.streams.video[0].codec_context.name == "h264"


def test_suggest_maps_csv_and_manifest_onto_vfr_times(tmp_path):
    times = [0.0]
    for step in ([0.04, 0.08] * 40):
        times.append(times[-1] + step)
    duration = times[-1] + 0.08
    csv_path = tmp_path / "ball.csv"
    rows = ["frame,seconds,x_px,y_px,confidence"]
    detected = set(range(2, 28)) | set(range(56, 80))
    for index, stamp in enumerate(times):
        if index in detected:
            rows.append(f"{index},{stamp},100,80,0.9")
        else:
            rows.append(f"{index},{stamp},,,")
    csv_path.write_text("\n".join(rows) + "\n")
    from_csv = suggest(tmp_path / "unused.mp4", times, duration, csv_path)
    assert from_csv == [
        {"start": times[2], "end": times[28]},
        {"start": times[56], "end": times[80]},
    ]

    manifest = tmp_path / "manifest.json"
    manifest.write_text(
        '[{"start_frame": 2, "end_frame": 27, "start_sec": 0.0, "end_sec": 9.0},'
        ' {"start_frame": 56, "end_frame": 80, "start_sec": 0.0, "end_sec": 9.0}]'
    )
    from_manifest = suggest(tmp_path / "unused.mp4", times, duration, manifest)
    assert from_manifest == [
        {"start": times[2], "end": times[28]},
        {"start": times[56], "end": duration},
    ]

    seconds_json = tmp_path / "proposal.json"
    seconds_json.write_text('{"intervals": [{"start": 2.0, "end": 6.0}, {"start": 8.0, "end": 12.0}]}')
    from_seconds = suggest(tmp_path / "unused.mp4", times, duration, seconds_json)
    assert from_seconds[0]["start"] == 2.0
    assert from_seconds[1]["end"] == 12.0


def test_sample_detector_finds_ten_separate_rallies(tmp_path):
    source = tmp_path / "sample.mp4"
    playback = tmp_path / "playback.mp4"
    make_sample(source)
    info = prepare(source, playback)
    intervals = suggest(source, info["times"], info["duration"], None)
    assert len(intervals) == 10
    for interval, (start, end) in zip(intervals, SAMPLE_WINDOWS):
        assert interval["end"] > interval["start"]
        assert interval["start"] < end and interval["end"] > start
        assert abs(interval["start"] - start) < 1.0
        assert interval["end"] <= end + 0.2
    for earlier, later in zip(intervals, intervals[1:]):
        assert later["start"] - earlier["end"] > 1.5


def test_suggest_runs_local_detector(tmp_path):
    source = tmp_path / "short.mp4"
    playback = tmp_path / "short-play.mp4"
    _write_vfr_clip(source, [i * 40 for i in range(40)], with_audio=False)
    info = prepare(source, playback)
    intervals = suggest(source, info["times"], info["duration"], None)
    assert isinstance(intervals, list)
    for item in intervals:
        assert item["end"] >= item["start"]
        assert 0.0 <= item["start"] <= info["duration"] + 0.05


def _write_color_clip(path, seconds=6.0, fps=25, with_audio=True):
    path = Path(path)
    frames = int(seconds * fps)
    with av.open(str(path), mode="w") as output:
        video = output.add_stream("libx264", rate=fps)
        video.codec_context.width = 320
        video.codec_context.height = 240
        video.codec_context.pix_fmt = "yuv420p"
        video.codec_context.time_base = Fraction(1, fps)
        video.time_base = Fraction(1, fps)
        sound = None
        if with_audio:
            sound = output.add_stream("aac", rate=16000)
            sound.codec_context.layout = "mono"
        for index in range(frames):
            image = np.zeros((240, 320, 3), dtype=np.uint8)
            image[:, :] = (index * 3 % 256, 40, 200 - (index % 50))
            cv2.putText(image, f"{index}", (20, 120), cv2.FONT_HERSHEY_SIMPLEX, 1.4, (255, 255, 255), 2)
            frame = av.VideoFrame.from_ndarray(image, format="bgr24")
            frame.pts = index
            for packet in video.encode(frame):
                output.mux(packet)
        for packet in video.encode():
            output.mux(packet)
        if sound is not None:
            total = int(seconds * 16000)
            samples = (0.2 * np.sin(2 * np.pi * 330 * np.arange(total) / 16000)).astype(np.float32)
            hop = 1024
            pts = 0
            for start in range(0, total, hop):
                chunk = samples[start : start + hop]
                if len(chunk) < hop:
                    chunk = np.pad(chunk, (0, hop - len(chunk)))
                frame = av.AudioFrame.from_ndarray(chunk.reshape(1, -1), format="flt", layout="mono")
                frame.sample_rate = 16000
                frame.pts = pts
                pts += hop
                for packet in sound.encode(frame):
                    output.mux(packet)
            for packet in sound.encode():
                output.mux(packet)
    return path


def test_render_merges_overlaps_dedupes_ids_and_keeps_audio(tmp_path):
    source = _write_color_clip(tmp_path / "source.mp4", seconds=6.0, fps=25, with_audio=True)
    output = tmp_path / "reel.mp4"
    manifest = render(
        source,
        output,
        [
            {"id": "r1", "start": 1.0, "end": 2.0},
            {"id": "r1", "start": 1.2, "end": 2.2},
            {"id": "r2", "start": 2.1, "end": 3.0},
            {"id": "r3", "start": 4.5, "end": 5.2},
        ],
        before=0.2,
        after=0.2,
    )
    frames, times, audio_samples = _decode_video(output)
    assert output.is_file()
    assert len(frames) > 10
    assert audio_samples > 1000
    assert times[0] == pytest.approx(0.0, abs=0.05)
    assert manifest["rallyIds"] == ["r1", "r2", "r3"]
    assert len(manifest["clips"]) == 2
    assert manifest["clips"][0]["rallyIds"] == ["r1", "r2"]
    assert manifest["clips"][1]["rallyIds"] == ["r3"]
    assert manifest["clips"][0]["start"] == pytest.approx(0.8, abs=1e-6)
    assert manifest["clips"][0]["end"] == pytest.approx(3.2, abs=1e-6)
    assert manifest["clips"][1]["outputStart"] == pytest.approx(manifest["clips"][0]["outputEnd"], abs=1e-6)
    first_mean = float(frames[0].mean())
    last_mean = float(frames[-1].mean())
    assert abs(first_mean - last_mean) > 1.0
    source_frames, source_times, _ = _decode_video(source)
    early = source_frames[min(range(len(source_times)), key=lambda i: abs(source_times[i] - 0.84))]
    late = source_frames[min(range(len(source_times)), key=lambda i: abs(source_times[i] - 5.36))]
    assert np.mean(np.abs(frames[0].astype(np.int16) - early.astype(np.int16))) < 12
    assert np.mean(np.abs(frames[-1].astype(np.int16) - late.astype(np.int16))) < 18
    assert times[-1] > times[0]
