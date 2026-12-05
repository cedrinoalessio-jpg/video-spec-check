"""Builds the ffmpeg command that makes a video compliant. It never runs it."""
from __future__ import annotations

import re
from pathlib import PurePath
from typing import Any

from .checks import RATIO_TOLERANCE, ratio_value
from .metadata import InvalidInput, VideoInfo

VIDEO_ENCODERS = {"h264": "libx264", "hevc": "libx265", "vp9": "libvpx-vp9", "av1": "libaom-av1"}
AUDIO_ENCODERS = {"aac": "aac", "mp3": "libmp3lame", "opus": "libopus"}

# The command is pasted into sh or cmd.exe, and no single escaping is safe for both.
# So the input name is rejected unless it uses only these characters.
_ALLOWED_NAME = re.compile(r"[\w .,/\\:+@#=~()\[\]-]+")
# Left unquoted only when no shell would treat it specially. Backslash is not here,
# so Windows paths always get double quotes.
_PLAIN_WORD = re.compile(r"[\w./:+\-]+")


def _quote(text: str) -> str:
    if _PLAIN_WORD.fullmatch(text):
        return text
    return '"' + text.replace('"', '\\"') + '"'


def _split_name(input_name: str) -> tuple[str, str]:
    """Returns (folder part, file name), splitting on both / and \\ whatever the host OS is."""
    if not _ALLOWED_NAME.fullmatch(input_name) or input_name.startswith("-") or input_name.endswith(("\\", "/")):
        raise InvalidInput(
            "input_name may only contain letters, digits, spaces and . , / \\ : + @ # = ~ ( ) [ ] - "
            "and must be a file name (not starting with '-', not ending with a slash or backslash)."
        )
    cut = max(input_name.rfind("/"), input_name.rfind("\\")) + 1
    folder, name = input_name[:cut], input_name[cut:]
    if name in ("", ".", ".."):
        raise InvalidInput("input_name must end with a file name, not '.' or '..'.")
    return folder, name


def build_command(input_name: str, key: str, spec: dict[str, Any], info: VideoInfo | None) -> tuple[str, list[str]]:
    notes: list[str] = []
    w, h = spec.get("width"), spec.get("height")
    folder, name = _split_name(input_name)
    output = folder + f"{PurePath(name).stem}_{key}.mp4"

    filters = ["setsar=1"]
    if w and h:
        filters = [f"scale={w}:{h}:force_original_aspect_ratio=decrease",
                   f"pad={w}:{h}:(ow-iw)/2:(oh-ih)/2:color=black", "setsar=1"]
    fps_in = info.fps if info else None
    fps_min, fps_max = spec.get("min_fps", 24), spec.get("max_fps", 60)
    if fps_in is None:
        fps_out = 30 if fps_min <= 30 <= fps_max else fps_max
    else:
        fps_out = min(max(fps_in, fps_min), fps_max)
    if fps_in is None or fps_out != fps_in:
        filters.append(f"fps={fps_out:g}")

    vc = spec.get("video_codecs", ["h264"])[0]
    ac = spec.get("audio_codecs", ["aac"])[0]
    args = ["ffmpeg", "-i", _quote(input_name), "-vf", f'"{",".join(filters)}"',
            "-c:v", VIDEO_ENCODERS.get(vc, "libx264")]

    duration = info.duration_s if info else None
    dmax = spec.get("max_duration_s")
    duration_out = duration
    if dmax and duration is not None and duration > dmax:
        args += ["-t", f"{dmax:g}"]
        notes.append(f"The video is trimmed to {dmax:g} s.")
        duration_out = dmax

    size, smax = (info.size_mb if info else None), spec.get("max_size_mb")
    if size and smax and duration_out and size > smax:
        total_kbps = smax * 1024 * 8 * 0.95 / duration_out
        video_kbps = max(int(total_kbps - 128), 100)
        args += ["-b:v", f"{video_kbps}k", "-maxrate", f"{video_kbps}k", "-bufsize", f"{video_kbps * 2}k"]
        notes.append(f"Video bitrate limited to {video_kbps} kbit/s to stay under {smax} MB.")
    else:
        args += ["-crf", "20", "-preset", "medium"]

    if vc in ("h264", "hevc"):
        args += ["-pix_fmt", "yuv420p"]
    if vc == "hevc":
        args += ["-tag:v", "hvc1"]
    args += ["-c:a", AUDIO_ENCODERS.get(ac, "aac"), "-b:a", "128k", "-ar", "48000",
             "-movflags", "+faststart", _quote(output)]

    dmin = spec.get("min_duration_s")
    if duration is not None and dmin and duration < dmin:
        notes.append(f"The video lasts {duration} s, less than the minimum of {dmin:g} s: it must be made longer "
                     "(for example by looping it with '-stream_loop 1' before '-i'); this command does not do it.")
    if w and h and spec.get("aspect_ratio") and info and info.width and info.height:
        expected = ratio_value(spec["aspect_ratio"])
        if abs(info.width / info.height - expected) / expected > RATIO_TOLERANCE:
            notes.append(f"The aspect ratio goes from {info.aspect_ratio} to {spec['aspect_ratio']} with black bars. "
                         f"To fill the screen by cropping instead, replace scale+pad with "
                         f"'scale={w}:{h}:force_original_aspect_ratio=increase,crop={w}:{h}'.")
    return " ".join(args), notes
