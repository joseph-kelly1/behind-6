"""Prepare match film, suggest rallies, render reels and map court pixels."""

from __future__ import annotations

import csv
import json
import sys
from fractions import Fraction
from functools import cache
from pathlib import Path

import av
import cv2
import numpy as np

_STARTER = Path(__file__).resolve().parent.parent / "starter"
if str(_STARTER) not in sys.path:
    sys.path.insert(0, str(_STARTER))

from clip_maker.segmenter import detect_rallies  # noqa: E402
from clip_maker.tracker import Detection  # noqa: E402
from vball import court  # noqa: E402

_TIME_BASE = Fraction(1, 90000)
# Seconds. The playback copy reuses the source video only if its keyframes are this close.
# The app's own encoder leaves up to 250 frames between them, about 8 seconds.
_MAX_KEYFRAME_GAP = 10.0
_COPY_PROFILES = {"Constrained Baseline", "Baseline", "Main", "High"}
# Decoded at the start of a film to check the times listed in the file.
_CHECK_FRAMES = 90
_SAMPLE_SECONDS = 60.0
_SAMPLE_FPS = 30
_SAMPLE_WIDTH = 960
_SAMPLE_HEIGHT = 540
_SAMPLE_RATE = 16000
_RALLY_STARTS = tuple(2.0 + 6.0 * i for i in range(10))
_RALLY_LENGTH = 3.4
SAMPLE_WINDOWS = tuple((start, start + _RALLY_LENGTH) for start in _RALLY_STARTS)
_COURT_CORNERS = np.float32([[50, 475], [910, 475], [700, 130], [260, 130]])


def calibrate(corners, point):
    """Map an image pixel to app metres from four court corners.

    corners are pixels in near-left, near-right, far-right, far-left order.
    App axes: near left (0, 0), far right (9, 18), net at y = 9.
    """
    image = np.float32(corners)
    if image.shape != (4, 2):
        raise ValueError("corners must be four [x, y] pixel pairs")
    # court.py uses x along the 18 m length and y along the 9 m width.
    model = np.float32([[0.0, 0.0], [0.0, 9.0], [18.0, 9.0], [18.0, 0.0]])
    homography = cv2.getPerspectiveTransform(model, image)
    mapped = court.to_court(homography, [point])[0]
    return {"x": float(mapped[1]), "y": float(mapped[0])}


def make_sample(path):
    """Write a 60 second browser-playable synthetic match clip."""
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    frame_count = int(round(_SAMPLE_SECONDS * _SAMPLE_FPS))
    audio = _sample_audio(frame_count / _SAMPLE_FPS)
    with av.open(str(path), mode="w", options={"movflags": "+faststart"}) as output:
        video = _add_video_stream(output, _SAMPLE_WIDTH, _SAMPLE_HEIGHT, _SAMPLE_FPS, Fraction(1, _SAMPLE_FPS))
        sound = _add_audio_stream(output, _SAMPLE_RATE, "mono")
        for index in range(frame_count):
            seconds = index / _SAMPLE_FPS
            frame = av.VideoFrame.from_ndarray(_draw_sample_frame(seconds), format="bgr24")
            frame.pts = index
            frame.time_base = Fraction(1, _SAMPLE_FPS)
            for packet in video.encode(frame):
                output.mux(packet)
        for packet in video.encode():
            output.mux(packet)
        _encode_audio(output, sound, audio, _SAMPLE_RATE, "mono")
    return path


def prepare(source, playback):
    """Write an H.264 playback copy and return source timing.

    A source that browsers can already play keeps its video stream. Any other
    source is encoded again.
    """
    source = Path(source)
    playback = Path(playback)
    if not source.is_file():
        raise FileNotFoundError(source)
    playback.parent.mkdir(parents=True, exist_ok=True)
    scan = _scan_video(source)
    if scan["copy"] and _copy_playback(source, playback, scan):
        times, duration, fps = scan["times"], scan["duration"], scan["fps"]
    else:
        times, duration, fps = _encode_playback(source, playback, scan)
    return {"duration": float(duration), "fps": float(fps), "times": times}


def _copy_playback(source, playback, scan):
    """Copy the video packets. Return False if the copy moved any frame time."""
    with av.open(str(source)) as incoming, av.open(
        str(playback), mode="w", options={"movflags": "+faststart"}
    ) as output:
        stream = incoming.streams.video[0]
        video = output.add_stream_from_template(stream)
        video.time_base = stream.time_base
        sound = _add_audio_stream(output, 48000, "stereo") if scan["has_audio"] else None
        shift = stream.start_time or 0
        for packet in incoming.demux(stream):
            if not packet.size:
                continue
            packet.pts -= shift
            packet.dts -= shift
            packet.stream = video
            output.mux(packet)
        if sound is not None:
            incoming.seek(0)
            resampler = av.AudioResampler(format="fltp", layout="stereo", rate=48000)
            _transcode_audio(incoming, output, sound, resampler)
    with av.open(str(playback)) as written:
        stream = written.streams.video[0]
        # A browser shows these times as they are, so no start offset is subtracted.
        stamps = sorted(
            float(packet.pts * packet.time_base) for packet in written.demux(stream) if packet.size
        )
    return len(stamps) == len(scan["times"]) and bool(np.allclose(stamps, scan["times"], rtol=0, atol=1e-6))


def _encode_playback(source, playback, scan):
    """Decode once, encode H.264 and take each frame time from the decoder."""
    width, height = scan["width"], scan["height"]
    times = []
    last_duration = None
    with av.open(str(source)) as incoming, av.open(
        str(playback), mode="w", options={"movflags": "+faststart"}
    ) as output:
        stream = incoming.streams.video[0]
        stream.codec_context.thread_type = "AUTO"
        origin = _stream_origin(stream)
        video = _add_video_stream(output, width, height, scan["fps"], _TIME_BASE)
        sound = _add_audio_stream(output, 48000, "stereo") if scan["has_audio"] else None
        for frame in incoming.decode(video=0):
            times.append(_frame_seconds(frame, origin))
            if frame.duration:
                last_duration = float(frame.duration * frame.time_base)
            encoded = _output_frame(frame, width, height)
            encoded.pts = int(round(times[-1] / float(_TIME_BASE)))
            encoded.time_base = _TIME_BASE
            for packet in video.encode(encoded):
                output.mux(packet)
        if not times:
            raise ValueError(f"no readable frames in {source}")
        for packet in video.encode():
            output.mux(packet)
        if sound is not None:
            incoming.seek(0)
            resampler = av.AudioResampler(format="fltp", layout="stereo", rate=48000)
            _transcode_audio(incoming, output, sound, resampler)
        duration, fps = _timing(times, last_duration, stream, incoming)
    return times, duration, fps


def _output_frame(frame, width, height):
    """Return the decoded frame upright, at the output size, ready to encode."""
    turns = frame.rotation // 90 % 4
    if not turns and frame.format.name == "yuv420p" and (frame.width, frame.height) == (width, height):
        # The encoder would otherwise repeat the source's frame types and durations.
        frame.pict_type = av.video.frame.PictureType.NONE
        frame.duration = 0
        return frame
    image = frame.to_ndarray(format="bgr24")
    if turns:
        # Phones store a sideways picture and ask the player to turn it.
        image = np.ascontiguousarray(np.rot90(image, turns))
    if image.shape[1] != width or image.shape[0] != height:
        image = cv2.resize(image, (width, height))
    return av.VideoFrame.from_ndarray(image, format="bgr24")


def suggest(source, times, duration, proposal=None, progress=None):
    """Return rally intervals in source seconds from a proposal or the local detector."""
    source = Path(source)
    times = [float(value) for value in times]
    duration = float(duration)
    if proposal is None:
        detections = _detect_balls(source, len(times), progress)
        return _intervals_from_detections(detections, times, duration)
    proposal = Path(proposal)
    suffix = proposal.suffix.lower()
    if suffix == ".json":
        return _intervals_from_json(proposal, times, duration)
    if suffix == ".csv":
        return _intervals_from_detections(_detections_from_csv(proposal), times, duration)
    raise ValueError("proposal must be a .json or .csv file")


def render(source, output, intervals, before, after, progress=None):
    """Cut padded rally windows into one chronological reel with original audio.

    progress(fraction) is called while frames are read. It may raise to stop.
    """
    source = Path(source)
    output = Path(output)
    if not source.is_file():
        raise FileNotFoundError(source)
    output.parent.mkdir(parents=True, exist_ok=True)
    times, duration, fps, width, height, has_audio = _probe_video(source)
    clips = _merge_render_clips(intervals, duration, float(before), float(after))
    if not clips:
        raise ValueError("no intervals to render")
    kept_frames = 0
    output_cursor_tick = 0
    for clip in clips:
        clip["startTick"] = int(round(clip["start"] / float(_TIME_BASE)))
        clip["endTick"] = int(round(clip["end"] / float(_TIME_BASE)))
        clip["outputStartTick"] = output_cursor_tick
        clip["outputEndTick"] = output_cursor_tick + clip["endTick"] - clip["startTick"]
        clip["outputStart"] = clip["outputStartTick"] * float(_TIME_BASE)
        clip["outputEnd"] = clip["outputEndTick"] * float(_TIME_BASE)
        output_cursor_tick = clip["outputEndTick"]
    with av.open(str(source)) as incoming, av.open(
        str(output), mode="w", options={"movflags": "+faststart"}
    ) as container:
        video = _add_video_stream(container, width, height, fps, _TIME_BASE)
        sound = _add_audio_stream(container, 48000, "stereo") if has_audio else None
        stream = incoming.streams.video[0]
        stream.codec_context.thread_type = "AUTO"
        origin = _stream_origin(stream)
        frame_index = 0
        last_output_tick = -1
        for frame in incoming.decode(video=0):
            stamp = _frame_seconds(frame, origin)
            frame_index += 1
            if progress is not None:
                progress(0.9 * min(1.0, frame_index / len(times)))
            clip = _clip_for_time(clips, stamp, duration)
            if clip is None:
                continue
            encoded = _output_frame(frame, width, height)
            source_tick = int(round(stamp / float(_TIME_BASE)))
            output_tick = clip["outputStartTick"] + max(0, source_tick - clip["startTick"])
            if output_tick <= last_output_tick:
                output_tick = last_output_tick + 1
            encoded.pts = output_tick
            encoded.time_base = _TIME_BASE
            for packet in video.encode(encoded):
                container.mux(packet)
            last_output_tick = output_tick
            kept_frames += 1
        for packet in video.encode():
            container.mux(packet)
        if has_audio:
            incoming.seek(0)
            _render_audio(incoming, container, sound, clips, duration, progress)
    if kept_frames == 0:
        raise ValueError("rendered reel has no frames")
    rally_ids = []
    for clip in clips:
        for rally_id in clip["rallyIds"]:
            if rally_id not in rally_ids:
                rally_ids.append(rally_id)
    return {
        "before": float(before),
        "after": float(after),
        "duration": output_cursor_tick * float(_TIME_BASE),
        "frames": kept_frames,
        "clips": [
            {
                "start": clip["start"],
                "end": clip["end"],
                "outputStart": clip["outputStart"],
                "outputEnd": clip["outputEnd"],
                "rallyIds": list(clip["rallyIds"]),
            }
            for clip in clips
        ],
        "rallyIds": rally_ids,
    }


def _merge_render_clips(intervals, duration, before, after):
    unique = []
    seen = {}
    for item in intervals or []:
        rally_id = item.get("id")
        start = float(item["start"])
        end = float(item["end"])
        if end < start:
            start, end = end, start
        key = rally_id if rally_id is not None else f"anon-{len(unique)}"
        if key in seen:
            current = seen[key]
            current["start"] = min(current["start"], start)
            current["end"] = max(current["end"], end)
            continue
        row = {"id": rally_id, "start": start, "end": end}
        seen[key] = row
        unique.append(row)
    windows = []
    for row in unique:
        start = max(0.0, row["start"] - before)
        end = min(duration, row["end"] + after) if duration else row["end"] + after
        if end <= start:
            continue
        windows.append({"start": start, "end": end, "rallyIds": [row["id"]] if row["id"] is not None else []})
    windows.sort(key=lambda item: (item["start"], item["end"]))
    merged = []
    for window in windows:
        if merged and window["start"] <= merged[-1]["end"]:
            merged[-1]["end"] = max(merged[-1]["end"], window["end"])
            for rally_id in window["rallyIds"]:
                if rally_id not in merged[-1]["rallyIds"]:
                    merged[-1]["rallyIds"].append(rally_id)
        else:
            merged.append(
                {
                    "start": window["start"],
                    "end": window["end"],
                    "rallyIds": list(window["rallyIds"]),
                }
            )
    return merged


def _clip_ticks(clip):
    return tuple(
        clip.get(f"{edge}Tick", int(round(clip[edge] / float(_TIME_BASE)))) for edge in ("start", "end")
    )


def _clip_for_time(clips, stamp, duration):
    tick = int(round(stamp / float(_TIME_BASE)))
    for clip in clips:
        start_tick, end_tick = _clip_ticks(clip)
        if start_tick <= tick < end_tick:
            return clip
        if tick >= end_tick and clip["end"] >= duration - 1e-6 and tick <= int(round(duration / float(_TIME_BASE))) + 1:
            return clip
    return None


def _render_audio(incoming, output, sound, clips, duration, progress=None):
    resampler = av.AudioResampler(format="fltp", layout="stereo", rate=48000)
    next_pts = 0
    origin = _stream_origin(incoming.streams.audio[0]) if incoming.streams.audio else 0.0
    for frame in incoming.decode(audio=0):
        if progress is not None:
            progress(0.95)
        converted = resampler.resample(frame)
        frames = converted if isinstance(converted, list) else [converted]
        stamp = _frame_seconds(frame, origin)
        for item in frames:
            if item is None:
                continue
            kept = _slice_audio_frame(item, stamp, clips, duration)
            if kept is None:
                continue
            kept.pts = next_pts
            kept.time_base = Fraction(1, kept.sample_rate)
            next_pts += kept.samples
            for packet in sound.encode(kept):
                output.mux(packet)
    flushed = resampler.resample(None)
    frames = flushed if isinstance(flushed, list) else [flushed]
    for item in frames:
        if item is None:
            continue
        item.pts = next_pts
        item.time_base = Fraction(1, item.sample_rate)
        next_pts += item.samples
        for packet in sound.encode(item):
            output.mux(packet)
    for packet in sound.encode():
        output.mux(packet)


def _slice_audio_frame(frame, stamp, clips, duration):
    rate = frame.sample_rate
    samples = frame.to_ndarray()
    count = frame.samples
    ticks = np.rint((stamp + np.arange(count) / rate) / float(_TIME_BASE))
    keep = np.zeros(count, dtype=bool)
    for clip in clips:
        start_tick, end_tick = _clip_ticks(clip)
        keep |= (ticks >= start_tick) & (ticks < end_tick)
        if clip["end"] >= duration - 1e-6:
            keep |= (ticks >= end_tick) & (ticks <= int(round(duration / float(_TIME_BASE))) + 1)
    if not np.any(keep):
        return None
    if np.all(keep):
        return frame
    sliced = samples[:, keep] if samples.ndim == 2 else samples[keep]
    sliced = np.ascontiguousarray(sliced)
    layout = frame.layout.name
    fmt = frame.format.name
    rebuilt = av.AudioFrame.from_ndarray(sliced, format=fmt, layout=layout)
    rebuilt.sample_rate = rate
    return rebuilt


def _add_video_stream(output, width, height, fps, time_base):
    stream = output.add_stream("libx264", rate=max(1, int(round(fps)) or 30))
    stream.codec_context.width = int(width)
    stream.codec_context.height = int(height)
    stream.codec_context.pix_fmt = "yuv420p"
    stream.codec_context.time_base = time_base
    stream.time_base = time_base
    stream.codec_context.options = {"crf": "23", "preset": "veryfast"}
    # PyAV splits each frame between threads by default, which is about three times slower at 1080p.
    stream.codec_context.thread_type = "FRAME"
    return stream


def _add_audio_stream(output, rate, layout):
    stream = output.add_stream("aac", rate=rate)
    stream.codec_context.layout = layout
    stream.codec_context.time_base = Fraction(1, rate)
    stream.time_base = Fraction(1, rate)
    return stream


def _probe_video(source):
    """Return frame times, duration, fps, even output size and whether there is audio."""
    scan = _scan_video(source)
    times, duration, fps = scan["times"], scan["duration"], scan["fps"]
    if not scan["exact"]:
        times, duration, fps = _decode_timing(source)
    return times, duration, fps, scan["width"], scan["height"], scan["has_audio"]


def _decode_timing(source):
    with av.open(str(source)) as container:
        stream = container.streams.video[0]
        stream.codec_context.thread_type = "AUTO"
        origin = _stream_origin(stream)
        times = []
        last_duration = None
        for frame in container.decode(video=0):
            times.append(_frame_seconds(frame, origin))
            if frame.duration:
                last_duration = float(frame.duration * frame.time_base)
        if not times:
            raise ValueError(f"no readable frames in {source}")
        duration, fps = _timing(times, last_duration, stream, container)
    return times, duration, fps


def _timing(times, last_duration, stream, container):
    fps = _average_fps(times, stream)
    if last_duration is None:
        last_duration = 1.0 / fps if fps > 0 else 0.0
    duration = times[-1] + last_duration
    if container.duration:
        duration = max(duration, float(container.duration) / 1_000_000)
    return duration, fps


def _scan_video(source):
    """List frame times from the file's packets without decoding the whole film.

    "exact" is True when these are the times a full decode gives. It stays False
    for anything unusual. "copy" is True when the playback copy can also keep the
    source video stream.
    """
    with av.open(str(source)) as container:
        if not container.streams.video:
            raise ValueError(f"no video stream in {source}")
        stream = container.streams.video[0]
        codec = stream.codec_context
        extradata = bytes(codec.extradata or b"")
        # Only H.264 in MP4 or MOV stores one whole frame in each packet in a way we can check.
        exact = "mp4" in container.format.name and codec.name == "h264" and extradata[:1] == b"\x01"
        stamps, keys, durations = [], [], {}
        last_dts = None
        for packet in container.demux(stream):
            if not packet.size:
                continue
            if packet.pts is None or packet.dts is None:
                exact = False
                continue
            if packet.is_discard or packet.is_corrupt or (last_dts is not None and packet.dts <= last_dts):
                exact = False
            last_dts = packet.dts
            stamps.append(packet.pts)
            durations[packet.pts] = packet.duration
            if packet.is_keyframe:
                keys.append(packet.pts)
            if exact:
                picture = _h264_picture(bytes(packet), extradata)
                # The first packet must be a clean starting point.
                exact = picture is not None and (len(stamps) > 1 or picture == 5)
        stamps.sort()
        exact = exact and bool(keys) and keys[0] == stamps[0] and len(durations) == len(stamps)
        origin = _stream_origin(stream)
        times = [float(pts * stream.time_base) - origin for pts in stamps]
        last_duration = next((durations[pts] for pts in reversed(stamps) if durations[pts]), None)
        if last_duration is not None:
            last_duration = float(last_duration * stream.time_base)
        duration, fps = _timing(times or [0.0], last_duration, stream, container)
        has_audio = bool(container.streams.audio)
        time_base = stream.time_base
        aspect = stream.sample_aspect_ratio
        browser_codec = codec.codec_tag == "avc1" and codec.profile in _COPY_PROFILES

    with av.open(str(source)) as container:
        stream = container.streams.video[0]
        stream.codec_context.thread_type = "AUTO"
        head = []
        first = None
        for frame in container.decode(video=0):
            first = first or (frame.width, frame.height, frame.format.name, frame.rotation)
            head.append(_frame_seconds(frame, origin))
            if not exact or len(head) >= _CHECK_FRAMES:
                break
        if first is None:
            raise ValueError(f"no readable frames in {source}")
    exact = exact and head == times[: len(head)] and _tail_matches(source, stamps, keys[-1], origin)

    width, height, pixels, rotation = first
    if rotation % 180:
        width, height = height, width
    gaps = [float((b - a) * time_base) for a, b in zip(keys, [*keys[1:], *stamps[-1:]])]
    copy = (
        exact
        and browser_codec
        and pixels == "yuv420p"
        and not rotation
        and width % 2 == 0
        and height % 2 == 0
        and aspect in (None, 0, 1)
        and times[0] == 0
        and max(gaps) <= _MAX_KEYFRAME_GAP
    )
    return {
        "exact": exact,
        "copy": copy,
        "times": times,
        "duration": duration,
        "fps": fps,
        "width": width - width % 2,
        "height": height - height % 2,
        "has_audio": has_audio,
    }


def _tail_matches(source, stamps, last_key, origin):
    """Decode from the last keyframe to catch a damaged or cut off ending."""
    with av.open(str(source)) as container:
        stream = container.streams.video[0]
        stream.codec_context.thread_type = "AUTO"
        container.seek(last_key, stream=stream)
        decoded = [
            _frame_seconds(frame, origin)
            for frame in container.decode(video=0)
            if frame.pts is not None and frame.pts >= last_key
        ]
        return decoded == [float(pts * stream.time_base) - origin for pts in stamps if pts >= last_key]


def _h264_picture(data, extradata):
    """Return the slice type of a packet that holds exactly one frame, or None.

    The result is 5 for an IDR frame and 1 otherwise. A new parameter set in the
    stream also gives None, because the picture format may change there.
    """
    prefix = (extradata[4] & 3) + 1
    at = 0
    pictures = []
    while at + prefix < len(data):
        size = int.from_bytes(data[at : at + prefix], "big")
        at += prefix
        if not size or at + size > len(data):
            return None
        kind = data[at] & 31
        # The top bit after the header is set on the first slice of a picture.
        if kind in (1, 5) and size > 1 and data[at + 1] & 0x80:
            pictures.append(kind)
        if kind in (7, 8) and data[at : at + size] not in extradata:
            return None
        at += size
    return pictures[0] if at == len(data) and len(pictures) == 1 else None


def _transcode_audio(incoming, output, sound, resampler):
    next_pts = 0
    for frame in incoming.decode(audio=0):
        next_pts = _encode_resampled(output, sound, resampler.resample(frame), next_pts)
    next_pts = _encode_resampled(output, sound, resampler.resample(None), next_pts)
    for packet in sound.encode():
        output.mux(packet)
    return next_pts


def _encode_resampled(output, sound, converted, next_pts):
    frames = converted if isinstance(converted, list) else [converted]
    for item in frames:
        if item is None:
            continue
        item.pts = next_pts
        item.time_base = Fraction(1, item.sample_rate)
        next_pts += item.samples
        for packet in sound.encode(item):
            output.mux(packet)
    return next_pts


def _encode_audio(output, stream, samples, rate, layout):
    samples = np.asarray(samples, dtype=np.float32)
    hop = 1024
    pts = 0
    channels = 1 if layout == "mono" else 2
    for start in range(0, len(samples), hop):
        chunk = samples[start : start + hop]
        if len(chunk) < hop:
            chunk = np.pad(chunk, (0, hop - len(chunk)))
        array = chunk.reshape(1, -1) if channels == 1 else np.stack([chunk, chunk])
        frame = av.AudioFrame.from_ndarray(array, format="flt" if channels == 1 else "fltp", layout=layout)
        frame.sample_rate = rate
        frame.pts = pts
        frame.time_base = Fraction(1, rate)
        pts += hop
        for packet in stream.encode(frame):
            output.mux(packet)
    for packet in stream.encode():
        output.mux(packet)


def _sample_audio(duration):
    total = int(round(duration * _SAMPLE_RATE))
    timeline = np.arange(total, dtype=np.float32) / _SAMPLE_RATE
    wave = 0.04 * np.sin(2 * np.pi * 196 * timeline)
    for start in _RALLY_STARTS:
        mask = (timeline >= start) & (timeline < start + 0.12)
        wave[mask] += 0.25 * np.sin(2 * np.pi * 660 * timeline[mask])
    return np.clip(wave, -0.9, 0.9)


@cache
def _sample_background():
    image = np.zeros((_SAMPLE_HEIGHT, _SAMPLE_WIDTH, 3), dtype=np.uint8)
    image[:] = (36, 92, 48)
    cv2.fillConvexPoly(image, _COURT_CORNERS.astype(np.int32), (46, 128, 196))
    cv2.polylines(image, [_COURT_CORNERS.astype(np.int32)], True, (240, 240, 240), 2)
    near_left, near_right, far_right, far_left = _COURT_CORNERS
    net_left = _lerp(near_left, far_left, 0.5)
    net_right = _lerp(near_right, far_right, 0.5)
    cv2.line(image, _as_point(net_left), _as_point(net_right), (250, 250, 250), 2)
    for depth in (1.0 / 3.0, 2.0 / 3.0):
        left = _lerp(near_left, far_left, depth)
        right = _lerp(near_right, far_right, depth)
        cv2.line(image, _as_point(left), _as_point(right), (220, 220, 220), 1)
    return image


def _draw_sample_frame(seconds):
    image = _sample_background().copy()
    ball = _ball_position(seconds)
    if ball is not None:
        cv2.circle(image, ball, 12, (250, 250, 250), -1)
        cv2.circle(image, ball, 12, (35, 35, 35), 2)
    # Keep the clock dark and off the court so the ball model does not treat it as play.
    cv2.putText(
        image,
        f"{seconds:05.2f}s",
        (20, 528),
        cv2.FONT_HERSHEY_SIMPLEX,
        0.7,
        (70, 130, 80),
        2,
        cv2.LINE_AA,
    )
    return image


def _ball_position(seconds):
    rally = _rally_index(seconds)
    if rally is None:
        return None
    start = _RALLY_STARTS[rally - 1]
    phase = (seconds - start) / _RALLY_LENGTH
    depth = 0.15 + 0.7 * (0.5 - 0.5 * np.cos(2 * np.pi * phase * 2))
    side = 0.25 + 0.5 * (0.5 + 0.5 * np.sin(2 * np.pi * phase * 3 + rally))
    near_left, near_right, far_right, far_left = _COURT_CORNERS
    left = _lerp(near_left, far_left, depth)
    right = _lerp(near_right, far_right, depth)
    point = _lerp(left, right, side)
    bounce = 18 * abs(np.sin(2 * np.pi * phase * 4))
    return int(point[0]), int(point[1] - bounce)


def _rally_index(seconds):
    for index, start in enumerate(_RALLY_STARTS, start=1):
        if start <= seconds < start + _RALLY_LENGTH:
            return index
    return None


def _lerp(a, b, t):
    return (1.0 - t) * np.asarray(a, dtype=np.float32) + t * np.asarray(b, dtype=np.float32)


def _as_point(value):
    return int(round(float(value[0]))), int(round(float(value[1])))


def _stream_origin(stream):
    if stream.start_time is not None:
        return float(stream.start_time * stream.time_base)
    return 0.0


def _frame_seconds(frame, origin):
    if frame.pts is None:
        return 0.0
    return float(frame.pts * frame.time_base) - origin


def _detect_balls(source, frame_count=0, progress=None):
    import analyze

    video = cv2.VideoCapture(str(source))
    try:
        if not video.isOpened():
            raise ValueError(f"could not read video {source}")
        detections = []
        for detection in analyze.track(video):
            detections.append(detection)
            if progress is not None and frame_count:
                progress(0.95 * min(1.0, len(detections) / frame_count))
        return detections
    finally:
        video.release()


def _detections_from_csv(path):
    detections = []
    with Path(path).open(newline="") as stream:
        reader = csv.DictReader(stream)
        for index, row in enumerate(reader):
            raw = (row.get("x_px") or row.get("x") or "").strip()
            if not raw:
                detections.append(None)
                continue
            y_raw = (row.get("y_px") or row.get("y") or "0").strip() or "0"
            conf_raw = (row.get("confidence") or "1").strip() or "1"
            detections.append(
                Detection(index, float(raw), float(y_raw), float(conf_raw))
            )
    return detections


def _intervals_from_json(path, times, duration):
    data = json.loads(Path(path).read_text())
    if isinstance(data, list):
        items = data
    elif isinstance(data, dict):
        items = data.get("intervals") or data.get("clips") or data.get("rallies") or []
    else:
        items = []
    intervals = []
    for item in items:
        if not isinstance(item, dict):
            continue
        if "start_frame" in item and "end_frame" in item and times:
            intervals.append(
                _frame_interval(int(item["start_frame"]), int(item["end_frame"]), times, duration)
            )
            continue
        start = item.get("start", item.get("start_sec"))
        end = item.get("end", item.get("end_sec"))
        if start is None or end is None:
            continue
        intervals.append({"start": float(start), "end": float(end)})
    return intervals


def _intervals_from_detections(detections, times, duration):
    if not detections:
        return []
    fps = _times_fps(times, duration)
    rallies = detect_rallies(detections, fps, gap_threshold_sec=1.5, min_duration_sec=1.0)
    intervals = []
    for rally in rallies:
        if times:
            intervals.append(_frame_interval(rally.start_frame, rally.end_frame, times, duration))
        else:
            start = rally.start_frame / fps
            end = (rally.end_frame + 1) / fps
            intervals.append({"start": float(start), "end": float(min(end, duration or end))})
    return intervals


def _frame_interval(start_frame, end_frame, times, duration):
    last = len(times) - 1
    start_frame = max(0, min(int(start_frame), last))
    end_frame = max(start_frame, min(int(end_frame), last))
    start = times[start_frame]
    next_index = end_frame + 1
    if next_index < len(times):
        end = times[next_index]
    else:
        end = duration if duration > start else start
    if end < start:
        end = start
    return {"start": float(start), "end": float(end)}


def _times_fps(times, duration):
    if len(times) >= 2 and times[-1] > times[0]:
        return (len(times) - 1) / (times[-1] - times[0])
    if times and duration > 0:
        return len(times) / duration
    return 30.0


def _average_fps(times, stream):
    if len(times) >= 2 and times[-1] > times[0]:
        return (len(times) - 1) / (times[-1] - times[0])
    rate = stream.average_rate or stream.base_rate or stream.guessed_rate
    if rate:
        return float(rate)
    return 30.0
