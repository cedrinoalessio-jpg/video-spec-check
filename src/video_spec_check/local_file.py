"""Local mode only: reads a video file from this computer with ffmpeg (bundled in imageio-ffmpeg, or on PATH).
The hosted server never imports this module."""
from __future__ import annotations

import os
import re
import shutil
import subprocess
from pathlib import Path
from typing import Any

from .metadata import InvalidInput, VideoInfo, from_fields

ENV_DIR = "VIDEO_SPEC_CHECK_DIR"


def resolve_path(path: str) -> Path:
    try:
        p = Path(path).expanduser()
        base = os.environ.get(ENV_DIR, "").strip()
        if not p.is_absolute() and base:
            p = Path(base).expanduser() / p
    except (RuntimeError, ValueError, OSError):  # e.g. "~unknownuser/a.mp4", NUL in the path
        raise InvalidInput(f"Invalid file path: {path!r}") from None
    return p


def parse_ffmpeg_output(text: str) -> dict[str, Any]:
    """Extracts video data from the stderr of `ffmpeg -i`."""
    f: dict[str, Any] = {"width": None, "height": None, "duration_s": None, "fps": None,
                         "video_codec": None, "audio_codec": None, "rotation": 0}
    m = re.search(r"Duration:\s*(\d+):(\d+):(\d+(?:\.\d+)?)", text)
    if m:
        f["duration_s"] = round(int(m[1]) * 3600 + int(m[2]) * 60 + float(m[3]), 3)
    lines = text.splitlines()
    video = next((r for r in lines if re.search(r"Stream #.*?: Video:", r)), None)
    if video:
        m = re.search(r"Video:\s*([\w\-]+)", video)
        if m:
            f["video_codec"] = m[1].lower()
        m = re.search(r"[,\s](\d{2,5})x(\d{2,5})(?=[\s,\[]|$)", video)
        if m:
            f["width"], f["height"] = int(m[1]), int(m[2])
        m = re.search(r"([\d.]+)\s*fps", video) or re.search(r"([\d.]+)\s*tbr", video)
        if m:
            try:
                f["fps"] = round(float(m[1]), 3)
            except ValueError:
                pass
    audio = next((r for r in lines if re.search(r"Stream #.*?: Audio:", r)), None)
    if audio:
        m = re.search(r"Audio:\s*([\w\-]+)", audio)
        if m:
            f["audio_codec"] = m[1].lower()
    m = re.search(r"rotation of\s*(-?\d+(?:\.\d+)?)\s*degrees", text) or re.search(r"rotate\s*:\s*(-?\d+)", text)
    if m:
        try:
            f["rotation"] = int(round(float(m[1])))
        except (ValueError, OverflowError):  # absurdly long digit string: treat as no rotation info
            pass
    return f


def find_ffmpeg() -> str:
    """The ffmpeg bundled in imageio-ffmpeg (the 'local' extra) if installed, else ffmpeg on PATH.
    A plain install (for example from the MCP registry, without the extra) works when ffmpeg is on PATH."""
    try:
        import imageio_ffmpeg
    except ImportError:
        imageio_ffmpeg = None
    if imageio_ffmpeg is not None:
        try:
            return imageio_ffmpeg.get_ffmpeg_exe()
        except Exception:  # imageio-ffmpeg without a binary for this platform: try PATH
            pass
    exe = shutil.which("ffmpeg")
    if exe:
        return exe
    raise InvalidInput("Reading files needs ffmpeg: install ffmpeg on PATH, or install video-spec-check[local] "
                       "(it brings a bundled ffmpeg).")


def read_file(path: str) -> tuple[VideoInfo, Path]:
    p = resolve_path(path)
    if not p.is_file():
        raise InvalidInput(f"File not found: {p}")
    exe = find_ffmpeg()
    try:
        r = subprocess.run([exe, "-hide_banner", "-i", str(p)], capture_output=True, text=True,
                           encoding="utf-8", errors="replace", timeout=60)
    except (OSError, subprocess.SubprocessError) as e:
        raise InvalidInput(f"Could not run ffmpeg: {e}") from None
    fields = parse_ffmpeg_output(r.stderr or "")
    if not fields["video_codec"]:
        raise InvalidInput(f"The file {p.name} has no video stream that ffmpeg can read.")
    info = from_fields(**fields, container=p.suffix.lower().lstrip("."), size_bytes=p.stat().st_size)
    return info, p
