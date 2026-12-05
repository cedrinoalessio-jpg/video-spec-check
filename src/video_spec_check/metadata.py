"""What we know about a video, from ffprobe's JSON output or from separate fields. No I/O here."""
from __future__ import annotations

import json
from dataclasses import asdict, dataclass
from fractions import Fraction
from math import gcd
from typing import Any

MAX_FFPROBE_BYTES = 256 * 1024
FFPROBE_COMMAND = "ffprobe -v quiet -print_format json -show_format -show_streams <file>"
MAX_FPS = 1000
MAX_CODEC_CHARS = 64
MAX_CONTAINER_CHARS = 200


class InvalidInput(ValueError):
    """Input the client must fix. The message is shown to the client as is."""


@dataclass(frozen=True)
class VideoInfo:
    width: int | None = None          # on screen, after rotation
    height: int | None = None
    rotation: int = 0
    duration_s: float | None = None
    fps: float | None = None
    video_codec: str | None = None
    audio_codec: str | None = None
    containers: tuple[str, ...] = ()
    size_bytes: int | None = None

    @property
    def aspect_ratio(self) -> str | None:
        if not self.width or not self.height:
            return None
        g = gcd(self.width, self.height) or 1
        return f"{self.width // g}:{self.height // g}"

    @property
    def size_mb(self) -> float | None:
        return None if self.size_bytes is None else round(self.size_bytes / (1024 * 1024), 3)

    def as_dict(self) -> dict[str, Any]:
        d = asdict(self)
        d["containers"] = list(self.containers)
        d["aspect_ratio"] = self.aspect_ratio
        d["size_mb"] = self.size_mb
        return d


def _number(name: str, value: Any, *, integer: bool) -> float | int | None:
    if value is None:
        return None
    if isinstance(value, bool):
        raise InvalidInput(f"{name} must be a number, got {value!r}.")
    try:
        number = float(value)
    except (TypeError, ValueError):
        raise InvalidInput(f"{name} must be a number, got {value!r}.") from None
    if number != number or number in (float("inf"), float("-inf")):
        raise InvalidInput(f"{name} must be a finite number.")
    return int(round(number)) if integer else number


def _text(name: str, value: Any, limit: int) -> str | None:
    if value is None:
        return None
    if not isinstance(value, str):
        raise InvalidInput(f"{name} must be text, got {value!r}.")
    value = value.strip().lower()
    if len(value) > limit:
        raise InvalidInput(f"{name} is longer than {limit} characters.")
    return value or None


def from_fields(*, width: Any = None, height: Any = None, duration_s: Any = None, fps: Any = None,
                video_codec: Any = None, audio_codec: Any = None, container: Any = None,
                size_bytes: Any = None, rotation: Any = 0) -> VideoInfo:
    """width/height as stored in the file (like ffprobe); rotation 90/270 swaps them to screen size."""
    w = _number("width", width, integer=True)
    h = _number("height", height, integer=True)
    if (w is None) != (h is None):
        raise InvalidInput("width and height go together: pass both or neither.")
    for name, v in (("width", w), ("height", h)):
        if v is not None and v <= 0:
            raise InvalidInput(f"{name} must be greater than 0, got {v}.")
    d = _number("duration_s", duration_s, integer=False)
    if d is not None and d < 0:
        raise InvalidInput(f"duration_s cannot be negative, got {d}.")
    f = _number("fps", fps, integer=False)
    if f is not None and not 0 < f <= MAX_FPS:
        raise InvalidInput(f"fps must be between 0 and {MAX_FPS}, got {f}.")
    s = _number("size_bytes", size_bytes, integer=True)
    if s is not None and s < 0:
        raise InvalidInput(f"size_bytes cannot be negative, got {s}.")
    r = _number("rotation", rotation if rotation is not None else 0, integer=True) % 360
    c = _text("container", container, MAX_CONTAINER_CHARS)
    containers = tuple(x.strip() for x in c.split(",") if x.strip()) if c else ()
    if w is not None and r in (90, 270):
        w, h = h, w
    return VideoInfo(w, h, r, None if d is None else round(d, 3), None if f is None else round(f, 3),
                     _text("video_codec", video_codec, MAX_CODEC_CHARS),
                     _text("audio_codec", audio_codec, MAX_CODEC_CHARS), containers, s)


def _rate(text: Any) -> float | None:
    try:
        value = Fraction(str(text))
    except (ValueError, ZeroDivisionError):
        return None
    return float(value) if value > 0 else None


def _rotation(stream: dict[str, Any]) -> float:
    for item in stream.get("side_data_list") or []:
        if isinstance(item, dict) and "rotation" in item:
            return float(item["rotation"])
    rotate = (stream.get("tags") or {}).get("rotate")
    return float(rotate) if rotate not in (None, "") else 0.0


def from_ffprobe(data: str | dict[str, Any]) -> VideoInfo:
    if isinstance(data, str):
        if len(data.encode("utf-8")) > MAX_FFPROBE_BYTES:
            raise InvalidInput("ffprobe_json is larger than 256 KB: pass only the output of "
                               f"{FFPROBE_COMMAND}")
        try:
            data = json.loads(data)
        except ValueError:
            raise InvalidInput(f"ffprobe_json is not valid JSON. Run: {FFPROBE_COMMAND} "
                               "and pass its output unchanged.") from None
    if not isinstance(data, dict):
        raise InvalidInput(f"ffprobe_json must be a JSON object, the output of: {FFPROBE_COMMAND}")
    streams = data.get("streams")
    if not isinstance(streams, list):
        raise InvalidInput(f"ffprobe_json has no 'streams' list. Run: {FFPROBE_COMMAND}")
    streams = [s for s in streams if isinstance(s, dict)]
    video = next((s for s in streams if s.get("codec_type") == "video"
                  and not (s.get("disposition") or {}).get("attached_pic")), None)
    if video is None:
        raise InvalidInput("No video stream found in ffprobe_json (cover images are ignored).")
    audio = next((s for s in streams if s.get("codec_type") == "audio"), None)
    fmt = data.get("format") if isinstance(data.get("format"), dict) else {}
    try:
        rotation = _rotation(video)
    except (TypeError, ValueError):
        raise InvalidInput("ffprobe_json has an unreadable rotation value.") from None
    return from_fields(
        width=video.get("width"), height=video.get("height"),
        duration_s=fmt.get("duration") if fmt.get("duration") is not None else video.get("duration"),
        fps=_rate(video.get("avg_frame_rate")) or _rate(video.get("r_frame_rate")),
        video_codec=video.get("codec_name"), audio_codec=(audio or {}).get("codec_name"),
        container=fmt.get("format_name"), size_bytes=fmt.get("size"), rotation=rotation,
    )
