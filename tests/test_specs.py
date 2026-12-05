import json

import pytest

from video_spec_check import specs


def test_tiktok_requirements():
    key, spec, warning = specs.find_platform("tiktok")
    assert key == "tiktok" and warning is None
    assert spec["aspect_ratio"] == "9:16" and (spec["width"], spec["height"]) == (1080, 1920)
    assert "h264" in spec["video_codecs"] and spec["max_size_mb"] > 0


@pytest.mark.parametrize("name,key", [
    ("YouTube Shorts", "youtube_shorts"), ("shorts", "youtube_shorts"), ("Twitter", "x"),
    ("instagram-reels", "reels"), ("  TIKTOK ", "tiktok"),
])
def test_aliases_case_and_spaces(name, key):
    assert specs.find_platform(name)[0] == key


def test_unknown_platform_lists_available():
    with pytest.raises(specs.UnknownPlatform) as e:
        specs.find_platform("myspace")
    assert "tiktok" in e.value.available and "myspace" in str(e.value)


def test_notes_are_not_platforms():
    assert all(not k.startswith("_") for k in specs.load_specs()[0])


def test_override_file(tmp_path, monkeypatch):
    f = tmp_path / "specs.json"
    f.write_text(json.dumps({"TikTok": {"max_duration_s": 60}, "vimeo": {"name": "Vimeo"}}), encoding="utf-8")
    monkeypatch.setenv(specs.ENV_SPECS, str(f))
    _, spec, warning = specs.find_platform("tiktok")
    assert warning is None and spec["max_duration_s"] == 60 and spec["aspect_ratio"] == "9:16"
    assert specs.find_platform("vimeo")[1]["name"] == "Vimeo"


def test_broken_override_is_ignored_with_warning(tmp_path, monkeypatch):
    f = tmp_path / "specs.json"
    f.write_text("[1, 2]", encoding="utf-8")
    monkeypatch.setenv(specs.ENV_SPECS, str(f))
    _, spec, warning = specs.find_platform("tiktok")
    assert spec["max_duration_s"] == 600 and specs.ENV_SPECS in warning
