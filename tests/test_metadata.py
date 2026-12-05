import json
from pathlib import Path

import pytest

from video_spec_check.metadata import (
    FFPROBE_COMMAND, MAX_FFPROBE_BYTES, InvalidInput, VideoInfo, from_fields, from_ffprobe,
)

FIX = Path(__file__).parent / "fixtures"


def _fixture(name):
    return (FIX / f"{name}.json").read_text(encoding="utf-8")


def test_real_ffprobe_output_as_string():
    info = from_ffprobe(_fixture("landscape_h264"))
    assert (info.width, info.height, info.rotation) == (1920, 1080, 0)
    assert info.fps == 29.97 and info.video_codec == "h264" and info.audio_codec == "aac"
    assert info.duration_s == 2.0 and info.size_bytes > 0
    assert "mp4" in info.containers and "mov" in info.containers
    assert info.aspect_ratio == "16:9"


def test_real_ffprobe_output_as_object():
    assert from_ffprobe(json.loads(_fixture("landscape_h264"))) == from_ffprobe(_fixture("landscape_h264"))


def test_rotation_swaps_to_screen_size():
    info = from_ffprobe(_fixture("rotated_90"))
    assert (info.width, info.height, info.rotation) == (1080, 1920, 90)
    assert info.aspect_ratio == "9:16"


def _probe(streams, fmt=None):
    return {"streams": streams, "format": fmt if fmt is not None else {"format_name": "mov,mp4", "duration": "10.0", "size": "1048576"}}


VIDEO = {"codec_type": "video", "codec_name": "h264", "width": 1280, "height": 720, "avg_frame_rate": "25/1"}


def test_cover_art_stream_is_skipped():
    cover = {"codec_type": "video", "codec_name": "mjpeg", "width": 600, "height": 600, "disposition": {"attached_pic": 1}}
    info = from_ffprobe(_probe([cover, VIDEO]))
    assert (info.video_codec, info.width) == ("h264", 1280)


def test_fps_falls_back_to_r_frame_rate_and_tags_rotate():
    v = {**VIDEO, "avg_frame_rate": "0/0", "r_frame_rate": "30/1", "tags": {"rotate": "-90"}}
    info = from_ffprobe(_probe([v]))
    assert info.fps == 30.0 and info.rotation == 270 and (info.width, info.height) == (720, 1280)


def test_missing_values_stay_unknown():
    v = {"codec_type": "video", "codec_name": "h264", "width": 1280, "height": 720}
    info = from_ffprobe(_probe([v], fmt={"format_name": "matroska,webm"}))
    assert info.fps is None and info.size_bytes is None and info.duration_s is None and info.audio_codec is None
    assert info.size_mb is None


def test_duration_from_stream_when_format_has_none():
    info = from_ffprobe(_probe([{**VIDEO, "duration": "4.5"}], fmt={"format_name": "mov,mp4"}))
    assert info.duration_s == 4.5


@pytest.mark.parametrize("data,words", [
    ("not json", "not valid JSON"),
    ("[1, 2]", "JSON object"),
    (_probe([{"codec_type": "audio", "codec_name": "aac"}]), "No video stream"),
    ({"format": {}}, "streams"),
    ("x" * (MAX_FFPROBE_BYTES + 1), "256 KB"),
    (_probe([{**VIDEO, "width": 0}]), "width"),
])
def test_bad_ffprobe_input(data, words):
    with pytest.raises(InvalidInput, match=words):
        from_ffprobe(data)


def test_error_for_bad_json_shows_the_command():
    with pytest.raises(InvalidInput) as e:
        from_ffprobe("nope")
    assert FFPROBE_COMMAND in str(e.value)


def test_fields():
    info = from_fields(width=1920, height=1080, duration_s=12.5, fps=30, video_codec="H264 ",
                       audio_codec="aac", container="MP4", size_bytes=10 * 1024 * 1024)
    assert info == VideoInfo(1920, 1080, 0, 12.5, 30.0, "h264", "aac", ("mp4",), 10485760)
    assert info.size_mb == 10.0


def test_fields_rotation_swaps():
    info = from_fields(width=1920, height=1080, rotation=-90)
    assert (info.width, info.height, info.rotation) == (1080, 1920, 270)


@pytest.mark.parametrize("kwargs,field", [
    ({"width": 0, "height": 10}, "width"),
    ({"width": 10, "height": -1}, "height"),
    ({"width": 10}, "height"),
    ({"fps": 0}, "fps"),
    ({"fps": 1001}, "fps"),
    ({"duration_s": -1}, "duration_s"),
    ({"size_bytes": -5}, "size_bytes"),
    ({"width": True, "height": 10}, "width"),
    ({"width": "wide", "height": 10}, "width"),
    ({"video_codec": "x" * 65}, "video_codec"),
    ({"container": "y" * 201}, "container"),
])
def test_bad_fields(kwargs, field):
    with pytest.raises(InvalidInput, match=field):
        from_fields(**kwargs)


def test_as_dict_is_json_ready():
    d = from_ffprobe(_fixture("landscape_h264")).as_dict()
    json.dumps(d)
    assert d["aspect_ratio"] == "16:9" and d["containers"][0] == "mov" and "size_mb" in d


def _stream(**extra):
    return {**VIDEO, **extra}


@pytest.mark.parametrize("extra", [
    {"tags": "x"},
    {"side_data_list": "x"},
    {"side_data_list": ["x", 5]},
    {"disposition": 5},
])
def test_malformed_optional_stream_parts_are_ignored(extra):
    info = from_ffprobe(_probe([_stream(**extra)]))
    assert (info.video_codec, info.width, info.height, info.rotation) == ("h264", 1280, 720, 0)


def test_unreadable_rotate_tag_is_invalid_input():
    with pytest.raises(InvalidInput, match="rotation"):
        from_ffprobe(_probe([_stream(tags={"rotate": "abc"})]))


@pytest.mark.parametrize("data,words", [
    ("[" * 100000, "not valid JSON"),
    ('{"streams": "\ud800"}', "UTF-8"),
    ("\ud800", "UTF-8"),
    (_probe([_stream(codec_name=5)]), "must be text"),
    (_probe([VIDEO], fmt={"format_name": "mov,mp4", "size": "1e400"}), "finite"),
    (_probe([_stream(tags={"rotate": "1e400"})]), "finite"),
])
def test_hostile_ffprobe_input_is_invalid_input(data, words):
    with pytest.raises(InvalidInput, match=words):
        from_ffprobe(data)


@pytest.mark.parametrize("rate", ["1e400", "1e9999999", "-30/1", "30/0", "abc", "30 fps", "0.0001/1"])
def test_unreadable_frame_rate_is_unknown(rate):
    info = from_ffprobe(_probe([_stream(avg_frame_rate=rate)]))
    assert info.fps is None


def test_out_of_range_frame_rate_falls_back_to_r_frame_rate():
    info = from_ffprobe(_probe([_stream(avg_frame_rate="90000/1", r_frame_rate="30/1")]))
    assert info.fps == 30.0


def test_out_of_range_frame_rate_without_fallback_is_unknown():
    info = from_ffprobe(_probe([_stream(avg_frame_rate="90000/1", r_frame_rate="90000/1")]))
    assert info.fps is None


def test_na_numeric_fields_are_unknown():
    info = from_ffprobe(_probe([_stream(duration="N/A")],
                               fmt={"format_name": "mov,mp4", "duration": "N/A", "size": "N/A"}))
    assert info.duration_s is None and info.size_bytes is None and info.size_mb is None


def test_na_format_duration_falls_back_to_stream_duration():
    info = from_ffprobe(_probe([_stream(duration="4.5")], fmt={"format_name": "mov,mp4", "duration": "N/A"}))
    assert info.duration_s == 4.5


BIG = 10 ** 400  # 401 digits: well under 256 KB, far beyond float range


def test_400_digit_frame_rate_is_unknown():
    info = from_ffprobe(json.dumps(_probe([_stream(avg_frame_rate="9" * 400)])))
    assert info.fps is None


def test_400_digit_rotation_is_invalid_input():
    data = json.dumps(_probe([_stream(side_data_list=[{"rotation": BIG}])]))
    with pytest.raises(InvalidInput, match="rotation"):
        from_ffprobe(data)


@pytest.mark.parametrize("data,field", [
    (json.dumps(_probe([_stream(width=BIG)])), "width"),
    (json.dumps(_probe([VIDEO], fmt={"format_name": "mov,mp4", "duration": BIG})), "duration_s"),
    (json.dumps(_probe([VIDEO], fmt={"format_name": "mov,mp4", "size": BIG})), "size_bytes"),
])
def test_400_digit_number_in_ffprobe_is_invalid_input(data, field):
    with pytest.raises(InvalidInput, match=field):
        from_ffprobe(data)


def test_400_digit_width_in_from_fields_is_invalid_input():
    with pytest.raises(InvalidInput, match="width"):
        from_fields(width=BIG, height=10)
