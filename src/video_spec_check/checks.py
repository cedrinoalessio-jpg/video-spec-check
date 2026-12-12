"""Compares a VideoInfo with a platform's requirements."""
from __future__ import annotations

from typing import Any

from .metadata import VideoInfo

RATIO_TOLERANCE = 0.01


def ratio_value(ratio: str) -> float:
    a, b = ratio.split(":")
    return float(a) / float(b)


def differences(info: VideoInfo, spec: dict[str, Any], key: str = "") -> tuple[list[dict[str, Any]], list[str]]:
    """Returns (differences, fields that could not be verified because the data is missing)."""
    where = f" for {key}" if key else ""
    diff: list[dict[str, Any]] = []
    missing: list[str] = []

    def add(field: str, current: Any, required: Any, message: str, blocking: bool = True) -> None:
        diff.append({"field": field, "current": current, "required": required, "blocking": blocking,
                     "message": message})

    w, h = info.width, info.height
    if w and h:
        if spec.get("aspect_ratio"):
            expected = ratio_value(spec["aspect_ratio"])
            if abs(w / h - expected) / expected > RATIO_TOLERANCE:
                add("aspect_ratio", info.aspect_ratio, spec["aspect_ratio"],
                    f"Aspect ratio {info.aspect_ratio} instead of {spec['aspect_ratio']}{where}.")
        wmin, hmin = spec.get("min_width"), spec.get("min_height")
        if wmin and hmin and (w < wmin or h < hmin):
            short = []
            if w < wmin:
                short.append(f"width {w} px (minimum {wmin})")
            if h < hmin:
                short.append(f"height {h} px (minimum {hmin})")
            if w != h and wmin != hmin and (w > h) != (wmin > hmin) and h >= wmin and w >= hmin:
                # e.g. 1920x1080 for a 9:16 platform: the pixels are there, the orientation is wrong
                shape, wanted = ("landscape", "vertical") if w > h else ("vertical", "landscape")
                msg = (f"Resolution {w}x{h} does not fit the {wanted} format{where}: {' and '.join(short)}. "
                       f"The video is {shape}: rotate or crop it (see aspect_ratio).")
            else:
                msg = f"Resolution {w}x{h} is too small{where}: {' and '.join(short)}."
            add("resolution", f"{w}x{h}", f"at least {wmin}x{hmin} (width x height)", msg)
        elif spec.get("width") and spec.get("height") and (w, h) != (spec["width"], spec["height"]):
            add("resolution", f"{w}x{h}", f"{spec['width']}x{spec['height']}",
                f"Resolution {w}x{h} differs from the recommended {spec['width']}x{spec['height']}{where}.",
                blocking=False)
    elif spec.get("min_width") or spec.get("width") or spec.get("aspect_ratio"):
        missing.append("resolution")

    d = info.duration_s
    if d is None:
        if spec.get("min_duration_s") is not None or spec.get("max_duration_s") is not None:
            missing.append("duration")
    else:
        if spec.get("min_duration_s") is not None and d < spec["min_duration_s"]:
            add("duration", d, f">= {spec['min_duration_s']} s",
                f"Duration {d} s is below the minimum of {spec['min_duration_s']} s{where}.")
        if spec.get("max_duration_s") is not None and d > spec["max_duration_s"]:
            add("duration", d, f"<= {spec['max_duration_s']} s",
                f"Duration {d} s is above the maximum of {spec['max_duration_s']} s{where}.")

    fps = info.fps
    if fps is None:
        if spec.get("min_fps") is not None or spec.get("max_fps") is not None:
            missing.append("fps")
    else:
        if spec.get("min_fps") is not None and fps < spec["min_fps"]:
            add("fps", fps, f">= {spec['min_fps']}", f"{fps} fps is below the minimum of {spec['min_fps']}{where}.")
        if spec.get("max_fps") is not None and fps > spec["max_fps"]:
            add("fps", fps, f"<= {spec['max_fps']}", f"{fps} fps is above the maximum of {spec['max_fps']}{where}.")

    if spec.get("video_codecs"):
        if info.video_codec is None:
            missing.append("video_codec")
        elif info.video_codec not in spec["video_codecs"]:
            add("video_codec", info.video_codec, spec["video_codecs"],
                f"Video codec {info.video_codec} is not accepted{where} ({', '.join(spec['video_codecs'])}).")

    if info.audio_codec and spec.get("audio_codecs") and info.audio_codec not in spec["audio_codecs"]:
        add("audio_codec", info.audio_codec, spec["audio_codecs"],
            f"Audio codec {info.audio_codec} is not accepted{where} ({', '.join(spec['audio_codecs'])}).")

    if spec.get("containers"):
        if not info.containers:
            missing.append("container")
        elif not set(info.containers) & set(spec["containers"]):
            current = ",".join(info.containers)
            add("container", current, spec["containers"],
                f"Container {current} is not accepted{where} ({', '.join(spec['containers'])}).")

    if spec.get("max_size_mb"):
        if info.size_mb is None:
            missing.append("size")
        elif info.size_mb > spec["max_size_mb"]:
            add("size", info.size_mb, f"<= {spec['max_size_mb']} MB",
                f"Size {info.size_mb} MB is above the maximum of {spec['max_size_mb']} MB{where}.")
    return diff, missing


def check(info: VideoInfo, key: str, spec: dict[str, Any]) -> dict[str, Any]:
    diff, missing = differences(info, spec, key)
    return {
        "platform": key,
        "video": info.as_dict(),
        "compliant": not missing and not any(d["blocking"] for d in diff),
        "differences": diff,
        "not_verified": missing,
    }
