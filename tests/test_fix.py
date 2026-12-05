import shutil
import subprocess

import pytest

from video_spec_check.fix import build_command
from video_spec_check.metadata import InvalidInput, VideoInfo
from video_spec_check.specs import find_platform


def _spec(name):
    return find_platform(name)[1]


def test_generic_command_without_info():
    cmd, notes = build_command("clip.mp4", "reels", _spec("reels"), None)
    assert cmd.startswith("ffmpeg -i clip.mp4 ")
    assert "scale=1080:1920" in cmd and "pad=1080:1920" in cmd and "fps=30" in cmd
    assert "libx264" in cmd and "-pix_fmt yuv420p" in cmd and cmd.endswith("clip_reels.mp4")


def test_short_low_fps_landscape_video():
    info = VideoInfo(320, 240, 0, 2.0, 10.0, "mpeg4", None, ("mp4",), 1000)
    cmd, notes = build_command("prova.mp4", "reels", _spec("reels"), info)
    assert "fps=23" in cmd
    assert any("minimum of 3 s" in n for n in notes)
    assert any("black bars" in n for n in notes)


def test_too_long_and_too_big_limits_bitrate_and_trims():
    info = VideoInfo(1280, 720, 0, 300.0, 30.0, "h264", "aac", ("mp4",), 900 * 1024 * 1024)
    cmd, notes = build_command("long.mp4", "x", _spec("x"), info)
    assert "-t 140" in cmd and "-b:v " in cmd and "-crf" not in cmd
    assert any("trimmed to 140 s" in n for n in notes) and any("kbit/s" in n for n in notes)


def test_names_with_spaces_are_quoted():
    cmd, _ = build_command("my clip.mov", "tiktok", _spec("tiktok"), None)
    assert '-i "my clip.mov"' in cmd and '"my clip_tiktok.mp4"' in cmd


def test_hevc_gets_hvc1_tag():
    spec = {**_spec("tiktok"), "video_codecs": ["hevc"]}
    cmd, _ = build_command("a.mp4", "tiktok", spec, None)
    assert "libx265" in cmd and "-tag:v hvc1" in cmd


@pytest.mark.skipif(shutil.which("ffmpeg") is None, reason="system ffmpeg not in PATH")
def test_command_really_produces_a_compliant_file(tmp_path):
    """Runs the proposed command (only in this test) and checks the result with ffprobe."""
    from video_spec_check.checks import check
    from video_spec_check.metadata import from_ffprobe

    src = tmp_path / "in.mp4"
    subprocess.run(["ffmpeg", "-hide_banner", "-loglevel", "error", "-y", "-f", "lavfi",
                    "-i", "testsrc=size=640x360:rate=10:duration=4", "-f", "lavfi", "-i", "sine=duration=4",
                    "-c:v", "mpeg4", "-c:a", "aac", "-shortest", str(src)], check=True)
    cmd, _ = build_command(str(src), "reels", _spec("reels"), VideoInfo(640, 360, 0, 4.0, 10.0, "mpeg4", "aac", ("mp4",), src.stat().st_size))
    # shell=True only here, in a test: the command is ours and is written for a shell (quoted -vf filter).
    subprocess.run(cmd.replace("ffmpeg ", "ffmpeg -hide_banner -loglevel error -y ", 1), shell=True, check=True, cwd=tmp_path)
    out = tmp_path / "in_reels.mp4"
    probe = subprocess.run(["ffprobe", "-v", "quiet", "-print_format", "json", "-show_format", "-show_streams", str(out)],
                           capture_output=True, text=True, check=True).stdout
    r = check(from_ffprobe(probe), "reels", _spec("reels"))
    assert r["compliant"] is True, r["differences"]


def test_windows_path_is_double_quoted_and_output_keeps_folder():
    cmd, _ = build_command("C:\\v\\clip.mp4", "reels", _spec("reels"), None)
    assert '-i "C:\\v\\clip.mp4"' in cmd and cmd.endswith('"C:\\v\\clip_reels.mp4"')


def test_normal_name_with_spaces_and_parentheses_works():
    cmd, _ = build_command("my clip (1).mov", "reels", _spec("reels"), None)
    assert '-i "my clip (1).mov"' in cmd and cmd.endswith('"my clip (1)_reels.mp4"')


@pytest.mark.parametrize("hostile", [
    "a$(id).mp4",
    "a`id`.mp4",
    "a%PATH%.mp4",
    "a!b.mp4",
    'a\\"&calc.mp4',
    "x\\",
    "-y",
    ".",
    "..",
    "/",
])
def test_hostile_input_name_is_rejected(hostile):
    with pytest.raises(InvalidInput, match="input_name"):
        build_command(hostile, "reels", _spec("reels"), None)
