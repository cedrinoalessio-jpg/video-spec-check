import subprocess

import pytest

from video_spec_check import local_file
from video_spec_check.metadata import InvalidInput

FFMPEG_OUTPUT = """\
Input #0, mov,mp4,m4a,3gp,3g2,mj2, from 'clip.mp4':
  Duration: 00:01:05.50, start: 0.000000, bitrate: 2000 kb/s
  Stream #0:0[0x1](und): Video: h264 (High) (avc1 / 0x31637661), yuv420p(progressive), 1920x1080 [SAR 1:1 DAR 16:9], 1900 kb/s, 29.97 fps, 29.97 tbr, 30k tbn (default)
  Stream #0:1[0x2](und): Audio: aac (LC) (mp4a / 0x6134706D), 48000 Hz, stereo, fltp, 128 kb/s (default)
"""


def _make_video(folder, name="prova.mp4", size="320x240", duration=2, fps=10):
    """Small mpeg4 video made with the ffmpeg bundled in imageio-ffmpeg."""
    import imageio_ffmpeg
    out = folder / name
    subprocess.run([imageio_ffmpeg.get_ffmpeg_exe(), "-hide_banner", "-loglevel", "error", "-y", "-f", "lavfi",
                    "-i", f"testsrc=size={size}:rate={fps}:duration={duration}", "-c:v", "mpeg4", str(out)],
                   check=True, capture_output=True)
    return out


def test_parse_ffmpeg_output():
    f = local_file.parse_ffmpeg_output(FFMPEG_OUTPUT)
    assert f == {"width": 1920, "height": 1080, "duration_s": 65.5, "fps": 29.97,
                 "video_codec": "h264", "audio_codec": "aac", "rotation": 0}


def test_parse_rotation():
    f = local_file.parse_ffmpeg_output(FFMPEG_OUTPUT + "      displaymatrix: rotation of -90.00 degrees\n")
    assert f["rotation"] == -90


def test_read_real_file(tmp_path):
    info, path = local_file.read_file(str(_make_video(tmp_path)))
    assert (info.width, info.height, info.video_codec, info.fps) == (320, 240, "mpeg4", 10.0)
    assert info.containers == ("mp4",) and info.size_bytes == path.stat().st_size and info.duration_s == 2.0


def test_relative_path_uses_dir_env(tmp_path, monkeypatch):
    _make_video(tmp_path, "clip.mp4")
    monkeypatch.setenv(local_file.ENV_DIR, str(tmp_path))
    assert local_file.read_file("clip.mp4")[1] == tmp_path / "clip.mp4"


def test_missing_file():
    with pytest.raises(InvalidInput, match="File not found"):
        local_file.read_file("does-not-exist.mp4")


def test_file_without_video(tmp_path):
    f = tmp_path / "note.mp4"
    f.write_text("not a video", encoding="utf-8")
    with pytest.raises(InvalidInput, match="no video stream"):
        local_file.read_file(str(f))


def test_unknown_user_in_path_is_invalid_input():
    with pytest.raises(InvalidInput, match="Invalid file path"):
        local_file.read_file("~no_such_user_xyz/a.mp4")


def test_malformed_rotation_is_ignored_not_a_crash():
    for text in ("rotation of . degrees", "rotation of 1.2.3 degrees", "rotation of " + "9" * 400 + " degrees"):
        assert local_file.parse_ffmpeg_output(FFMPEG_OUTPUT + f"      displaymatrix: {text}\n")["rotation"] == 0


def test_without_the_local_extra_the_error_says_what_to_install(tmp_path, monkeypatch):
    import builtins

    import pytest

    from video_spec_check.metadata import InvalidInput
    f = tmp_path / "clip.mp4"
    f.write_bytes(b"x")
    real_import = builtins.__import__

    def no_imageio(name, *a, **k):
        if name == "imageio_ffmpeg":
            raise ImportError(name)
        return real_import(name, *a, **k)
    monkeypatch.setattr(builtins, "__import__", no_imageio)
    monkeypatch.setattr(local_file.shutil, "which", lambda name: None)
    with pytest.raises(InvalidInput, match="needs ffmpeg.*\[local\]"):
        local_file.read_file(str(f))


def test_without_extra_uses_ffmpeg_on_path(monkeypatch):
    import builtins
    real_import = builtins.__import__

    def no_imageio(name, *a, **k):
        if name == "imageio_ffmpeg":
            raise ImportError(name)
        return real_import(name, *a, **k)
    monkeypatch.setattr(builtins, "__import__", no_imageio)
    monkeypatch.setattr(local_file.shutil, "which", lambda name: "/usr/bin/ffmpeg" if name == "ffmpeg" else None)
    assert local_file.find_ffmpeg() == "/usr/bin/ffmpeg"
