from fractions import Fraction

import av
import cv2
import numpy as np
import pytest

from vision.media import _probe_video, _scan_video, prepare, render

STEADY = [i * 40 for i in range(150)]
VARIABLE = [sum((33, 67, 40, 100)[j % 4] for j in range(i)) for i in range(150)]
B_FRAMES = "bframes=3:b-adapt=0"


def _write(path, pts_ms, params="", codec="libx264", pix_fmt="yuv420p", rotation=0, options=None):
    """Write a clip with one frame at each millisecond time. The left half is white."""
    with av.open(str(path), mode="w") as output:
        video = output.add_stream(codec, rate=25)
        video.codec_context.width = 320
        video.codec_context.height = 240
        video.codec_context.pix_fmt = pix_fmt
        video.codec_context.time_base = Fraction(1, 1000)
        video.time_base = Fraction(1, 1000)
        video.codec_context.options = {"preset": "veryfast", **(options or {})}
        if params:
            video.codec_context.options = {**video.codec_context.options, "x264-params": params}
        if rotation:
            video.set_display_rotation(rotation)
        for index, pts in enumerate(pts_ms):
            image = np.zeros((240, 320, 3), dtype=np.uint8)
            image[:, :160] = 255
            image[200:, 200:] = (index * 7) % 250
            frame = av.VideoFrame.from_ndarray(image, format="bgr24")
            frame.pts = pts
            frame.time_base = Fraction(1, 1000)
            for packet in video.encode(frame):
                output.mux(packet)
        for packet in video.encode():
            output.mux(packet)
    return path


def _decoded_times(path, origin=True):
    """The times as the old import read them: one thread, every frame."""
    with av.open(str(path)) as container:
        stream = container.streams.video[0]
        start = float(stream.start_time * stream.time_base) if origin and stream.start_time is not None else 0.0
        return [float(frame.pts * frame.time_base) - start for frame in container.decode(video=0)]


def _packets(path):
    with av.open(str(path)) as container:
        return [bytes(packet) for packet in container.demux(video=0) if packet.size]


@pytest.mark.parametrize(
    "name, pts, params, copies",
    [
        ("steady.mp4", STEADY, "bframes=0", True),
        ("variable.mp4", VARIABLE, "bframes=0:keyint=50", True),
        ("bframes.mp4", STEADY, B_FRAMES, True),
        ("variable-bframes.mov", VARIABLE, B_FRAMES + ":keyint=50", True),
        ("late-start.mp4", [pts + 5000 for pts in STEADY], B_FRAMES, True),
        ("open-gop.mp4", STEADY, B_FRAMES + ":open-gop=1:keyint=30", True),
        ("edit-list.mp4", [pts - 400 for pts in STEADY], "bframes=0", False),
        ("matroska.mkv", VARIABLE, B_FRAMES, False),
        ("sparse-keyframes.mp4", STEADY + [pts + 6000 for pts in STEADY], "keyint=600:scenecut=0", False),
    ],
)
def test_prepare_returns_the_decoded_times_and_picks_copy_or_encode(tmp_path, name, pts, params, copies):
    source = _write(tmp_path / name, pts, params)
    expected = _decoded_times(source)
    playback = tmp_path / "playback.mp4"

    assert _probe_video(source)[0] == expected
    info = prepare(source, playback)

    assert info["times"] == expected
    # The playback file shows each frame at the time the app stored for it.
    assert _decoded_times(playback, origin=False) == pytest.approx(expected, abs=1e-5)
    assert (_packets(playback) == _packets(source)) is copies


@pytest.mark.parametrize(
    "codec, pix_fmt",
    [("libx264", "yuv444p"), ("libx264", "yuv420p10le"), ("libx264", "yuvj420p"), ("mpeg4", "yuv420p")],
)
def test_prepare_encodes_video_a_browser_may_not_play(tmp_path, codec, pix_fmt):
    source = _write(tmp_path / "source.mp4", STEADY[:40], codec=codec, pix_fmt=pix_fmt)
    playback = tmp_path / "playback.mp4"

    assert not _scan_video(source)["copy"]
    info = prepare(source, playback)

    assert info["times"] == _decoded_times(source)
    with av.open(str(playback)) as container:
        codec_context = container.streams.video[0].codec_context
        assert (codec_context.name, codec_context.pix_fmt) == ("h264", "yuv420p")


def test_scan_does_not_trust_a_cut_off_film(tmp_path):
    whole = _write(tmp_path / "whole.mp4", STEADY, B_FRAMES)
    with av.open(str(whole)) as incoming, av.open(
        str(tmp_path / "fast.mp4"), "w", options={"movflags": "+faststart"}
    ) as output:
        video = output.add_stream_from_template(incoming.streams.video[0])
        for packet in incoming.demux(video=0):
            if packet.dts is not None:
                packet.stream = video
                output.mux(packet)
    data = (tmp_path / "fast.mp4").read_bytes()
    cut = tmp_path / "cut.mp4"
    cut.write_bytes(data[: len(data) * 3 // 4])

    assert not _scan_video(cut)["exact"]


@pytest.mark.parametrize("rotation", [90, 180, -90])
def test_prepare_and_render_turn_a_rotated_film_upright(tmp_path, rotation):
    source = _write(tmp_path / "phone.mp4", STEADY[:40], rotation=rotation)
    # OpenCV applies the rotation too, and the ball detector reads the source with it.
    capture = cv2.VideoCapture(str(source))
    upright = capture.read()[1]
    capture.release()
    playback = tmp_path / "playback.mp4"
    reel = tmp_path / "reel.mp4"

    prepare(source, playback)
    render(source, reel, [{"id": "r1", "start": 0.0, "end": 1.0}], 0.0, 0.0)

    for path in (playback, reel):
        with av.open(str(path)) as container:
            frame = next(container.decode(video=0))
            assert frame.rotation == 0
            image = frame.to_ndarray(format="bgr24")
        assert image.shape == upright.shape
        assert np.mean(np.abs(image.astype(np.int16) - upright.astype(np.int16))) < 8
