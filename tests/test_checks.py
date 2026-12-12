from video_spec_check.checks import check, differences
from video_spec_check.metadata import VideoInfo
from video_spec_check.specs import find_platform

GOOD_SHORT = VideoInfo(1080, 1920, 0, 30.0, 30.0, "h264", "aac", ("mov", "mp4"), 5 * 1024 * 1024)


def _spec(name):
    return find_platform(name)[1]


def test_compliant_video():
    r = check(GOOD_SHORT, "youtube_shorts", _spec("youtube_shorts"))
    assert r["compliant"] is True and r["differences"] == [] and r["not_verified"] == []
    assert r["platform"] == "youtube_shorts" and r["video"]["aspect_ratio"] == "9:16"


def test_landscape_low_fps_wrong_codec_for_shorts():
    info = VideoInfo(320, 240, 0, 2.0, 10.0, "mpeg4", "aac", ("mp4",), 1000)
    diff, missing = differences(info, _spec("youtube_shorts"), "youtube_shorts")
    fields = {d["field"] for d in diff}
    assert {"aspect_ratio", "resolution", "fps", "video_codec"} <= fields and missing == []
    res = next(d for d in diff if d["field"] == "resolution")
    assert res["blocking"] is True and res["message"] == ("Resolution 320x240 is too small for youtube_shorts: width 320 px "
                                                    "(minimum 720) and height 240 px (minimum 1280).")


def test_resolution_message_names_only_the_short_side():
    # 1920x1080 is wider than 720 but not tall enough: the message must say it is the height.
    info = VideoInfo(1920, 1080, 0, 30.0, 30.0, "h264", "aac", ("mp4",), 1000)
    diff, _ = differences(info, _spec("youtube_shorts"), "youtube_shorts")
    res = next(d for d in diff if d["field"] == "resolution")
    # ...and that the pixels are there: the problem is the orientation, not the size.
    assert res["message"] == ("Resolution 1920x1080 does not fit the vertical format for youtube_shorts: "
                              "height 1080 px (minimum 1280). The video is landscape: rotate or crop it "
                              "(see aspect_ratio).")
    assert res["blocking"] is True
    assert res["required"] == "at least 720x1280 (width x height)"


def test_recommended_resolution_is_only_advice():
    info = VideoInfo(720, 1280, 0, 30.0, 30.0, "h264", "aac", ("mp4",), 1000)
    r = check(info, "tiktok", _spec("tiktok"))
    assert r["compliant"] is True
    assert [d["field"] for d in r["differences"]] == ["resolution"] and r["differences"][0]["blocking"] is False


def test_too_long_too_big_wrong_container_and_audio():
    info = VideoInfo(1080, 1920, 0, 700.0, 30.0, "h264", "opus", ("matroska", "webm"), 300 * 1024 * 1024)
    diff, _ = differences(info, _spec("tiktok"))
    fields = {d["field"] for d in diff}
    assert {"duration", "audio_codec", "container", "size"} <= fields
    assert all(d["blocking"] for d in diff)


def test_container_any_of_the_ffprobe_names_is_enough():
    info = VideoInfo(1080, 1920, 0, 30.0, 30.0, "h264", "aac", ("mov", "mp4", "m4a"), 1000)
    assert "container" not in {d["field"] for d in differences(info, _spec("reels"))[0]}


def test_missing_data_is_not_verified_and_not_compliant():
    info = VideoInfo(1080, 1920, 0, None, None, "h264", None, (), None)
    r = check(info, "tiktok", _spec("tiktok"))
    assert r["differences"] == []
    assert r["not_verified"] == ["duration", "fps", "container", "size"]
    assert r["compliant"] is False


def test_missing_audio_is_fine():
    info = VideoInfo(1080, 1920, 0, 30.0, 30.0, "h264", None, ("mp4",), 1000)
    r = check(info, "reels", _spec("reels"))
    assert r["compliant"] is True and "audio_codec" not in r["not_verified"]


def test_missing_size_means_resolution_not_verified():
    r = check(VideoInfo(), "x", _spec("x"))
    assert r["not_verified"] == ["resolution", "duration", "fps", "video_codec", "container", "size"]


def test_aspect_ratio_only_spec_does_not_pass_unverified_resolution():
    r = check(VideoInfo(), "c", {"aspect_ratio": "9:16"})
    assert r["compliant"] is False and "resolution" in r["not_verified"]
