"""video-spec-check MCP server (official mcp 2.x SDK: MCPServer is the former FastMCP).

Two modes from one package:
- local (stdio, default): all tools, including those that read a video file on this computer;
- hosted (--http PORT or --uds PATH, behind the Greentech gateway): only the tools that work on the video's data.
  The module that opens files is never imported in this mode.
"""
from __future__ import annotations

from typing import Any

from mcp.server.mcpserver import MCPServer

from . import checks, fix, specs
from .metadata import FFPROBE_COMMAND, InvalidInput, VideoInfo, from_ffprobe, from_fields

NAME = "video-spec-check"
MAX_INPUT_NAME = 255

FIELDS_DOC = f"""
        ffprobe_json: preferred. The output of `{FFPROBE_COMMAND}`, as text or as a JSON object.
            Run ffprobe on the user's machine and pass its output unchanged.
        width, height: size as stored in the file (as ffprobe reports it), in pixels.
        duration_s: duration in seconds.
        fps: frame rate.
        video_codec, audio_codec: codec names as ffprobe reports them (e.g. "h264", "aac").
        container: container name(s), e.g. "mp4" or ffprobe's "mov,mp4,m4a,3gp,3g2,mj2".
        size_bytes: file size in bytes.
        rotation: rotation in degrees from the file's metadata; 90/270 swap width and height.
    Pass either ffprobe_json or the separate fields, not both. Missing fields are reported in
    "not_verified" and the video is not declared compliant."""


def _platform(name: str) -> tuple[str, dict[str, Any], dict[str, Any]] | dict[str, Any]:
    try:
        key, spec, warning = specs.find_platform(name)
    except specs.UnknownPlatform as e:
        return {"error": str(e), "available_platforms": e.available}
    return key, spec, ({"warning": warning} if warning else {})


def _info(ffprobe_json: Any, fields: dict[str, Any]) -> VideoInfo:
    given = {k: v for k, v in fields.items() if v is not None and not (k == "rotation" and not v)}
    if ffprobe_json is not None and given:
        raise InvalidInput("Pass either ffprobe_json or the separate fields, not both.")
    if ffprobe_json is None:
        if not given:
            raise InvalidInput(f"No video data. Run `{FFPROBE_COMMAND}` on the video and pass its output "
                               "as ffprobe_json, or pass the separate fields (width, height, duration_s, ...).")
        return from_fields(**fields)
    return from_ffprobe(ffprobe_json)


def _fix_result(key: str, spec: dict[str, Any], extra: dict[str, Any], input_name: str,
                info: VideoInfo | None) -> dict[str, Any]:
    result: dict[str, Any] = {"platform": key, **extra}
    verdict = None
    if info is not None:
        verdict = checks.check(info, key, spec)
        result["differences"] = verdict["differences"]
        result["not_verified"] = verdict["not_verified"]
        result["already_compliant"] = verdict["compliant"]
    command, notes = fix.build_command(input_name, key, spec, info)
    if verdict is not None and verdict["compliant"]:
        notes.insert(0, "The video is already compliant: the command is only useful to re-encode it anyway.")
    elif verdict is not None and verdict["not_verified"]:
        notes.insert(0, "Some requirements could not be verified because data was missing (see not_verified): "
                        "the video may or may not already be compliant.")
    result.update(command=command, notes=notes, executed=False)
    return result


def build_app(hosted: bool) -> MCPServer:
    app = MCPServer(NAME)

    def platform_specs(platform: str) -> dict[str, Any]:
        """Returns a platform's video requirements: recommended and minimum resolution, aspect ratio,
        min/max duration (seconds), fps range, accepted video and audio codecs, containers, max size (MB).

        Args:
            platform: "tiktok", "youtube_shorts", "reels", "instagram_feed", "youtube" or "x"
                (aliases like "shorts" or "twitter" work too).
        """
        found = _platform(platform)
        if isinstance(found, dict):
            return found
        key, spec, extra = found
        return {"platform": key, **spec, **extra}

    def check_metadata(platform: str, ffprobe_json: str | dict[str, Any] | None = None,
                       width: int | None = None, height: int | None = None, duration_s: float | None = None,
                       fps: float | None = None, video_codec: str | None = None, audio_codec: str | None = None,
                       container: str | None = None, size_bytes: int | None = None,
                       rotation: int = 0) -> dict[str, Any]:
        found = _platform(platform)
        if isinstance(found, dict):
            return found
        key, spec, extra = found
        try:
            info = _info(ffprobe_json, dict(width=width, height=height, duration_s=duration_s, fps=fps,
                                            video_codec=video_codec, audio_codec=audio_codec, container=container,
                                            size_bytes=size_bytes, rotation=rotation))
        except InvalidInput as e:
            return {"error": str(e)}
        return {**checks.check(info, key, spec), **extra}

    check_metadata.__doc__ = f"""Checks whether a video meets a platform's requirements, from the video's data
    (no file is uploaded). Returns "compliant", the "differences" (each with "blocking" true/false and a
    message) and "not_verified" (requirements that could not be checked because data was missing).

    Args:
        platform: "tiktok", "youtube_shorts", "reels", "instagram_feed", "youtube" or "x".
{FIELDS_DOC}
    """

    def fix_command_from_metadata(platform: str, ffprobe_json: str | dict[str, Any] | None = None,
                                  width: int | None = None, height: int | None = None,
                                  duration_s: float | None = None, fps: float | None = None,
                                  video_codec: str | None = None, audio_codec: str | None = None,
                                  container: str | None = None, size_bytes: int | None = None,
                                  rotation: int = 0, input_name: str = "input.mp4") -> dict[str, Any]:
        found = _platform(platform)
        if isinstance(found, dict):
            return found
        key, spec, extra = found
        if (not input_name or len(input_name) > MAX_INPUT_NAME
                or any(c in input_name for c in "\r\n\0")):
            return {"error": f"input_name must be a file name of 1 to {MAX_INPUT_NAME} characters on one line."}
        try:
            info = _info(ffprobe_json, dict(width=width, height=height, duration_s=duration_s, fps=fps,
                                            video_codec=video_codec, audio_codec=audio_codec, container=container,
                                            size_bytes=size_bytes, rotation=rotation))
        except InvalidInput as e:
            return {"error": str(e)}
        try:
            return _fix_result(key, spec, extra, input_name, info)
        except InvalidInput as e:   # input_name with characters the shell could interpret
            return {"error": str(e)}

    fix_command_from_metadata.__doc__ = f"""Proposes the ffmpeg command that makes the video compliant with the
    platform. It is NOT run: the user runs it on their machine. It scales to the recommended size (black bars
    if the aspect ratio differs), brings fps and codecs within limits, trims extra duration and, if needed,
    limits the bitrate to stay under the maximum size. Output file: same name + "_<platform>.mp4".

    Args:
        platform: "tiktok", "youtube_shorts", "reels", "instagram_feed", "youtube" or "x".
        input_name: the video's file name, used in the command (default "input.mp4").
{FIELDS_DOC}
    """

    for tool in (platform_specs, check_metadata, fix_command_from_metadata):
        app.tool()(tool)

    if not hosted:
        from . import local_file

        def check_file(path: str, platform: str = "") -> dict[str, Any]:
            """Local mode only. Reads a video file on this computer with the bundled ffmpeg (no network) and,
            if a platform is given, checks it like check_metadata.

            Args:
                path: path of the video file. If relative and VIDEO_SPEC_CHECK_DIR is set, it is looked up there.
                platform: optional, e.g. "youtube_shorts". Empty = only read the video's data.
            """
            result: dict[str, Any] = {}
            spec = key = None
            if platform.strip():
                found = _platform(platform)
                if isinstance(found, dict):
                    return found
                key, spec, extra = found
                result.update(extra)
            try:
                info, _ = local_file.read_file(path)
            except InvalidInput as e:
                return {**result, "error": str(e)}
            if spec is None:
                return {**result, "video": info.as_dict()}
            return {**checks.check(info, key, spec), **result}

        def fix_command_for_file(path: str, platform: str) -> dict[str, Any]:
            """Local mode only. Like fix_command_from_metadata, reading the video file on this computer.
            If the file cannot be read, proposes a generic command and says so in "warning". Never runs it.

            Args:
                path: path of the video file.
                platform: e.g. "reels", "tiktok", "youtube_shorts".
            """
            found = _platform(platform)
            if isinstance(found, dict):
                return found
            key, spec, extra = found
            try:
                info, resolved = local_file.read_file(path)
            except InvalidInput as e:
                try:
                    return {**_fix_result(key, spec, extra, path, None),
                            "warning": f"{str(e).rstrip('.')}. Generic command, computed without reading the file."}
                except InvalidInput as bad_name:
                    return {"error": f"{e}. {bad_name}"}
            try:
                return _fix_result(key, spec, extra, str(resolved), info)
            except InvalidInput as e:   # the path has characters the shell could interpret
                return {"error": str(e)}

        app.tool()(check_file)
        app.tool()(fix_command_for_file)
    return app


# Over a Unix socket the Host header is whatever the client puts in the URL: the gateway uses http://localhost/mcp.
# The DNS rebinding check stays on (a browser page cannot reach a Unix socket anyway, but it costs nothing).
UDS_ALLOWED_HOSTS = ["localhost", "localhost:*", "127.0.0.1", "127.0.0.1:*"]
UDS_ALLOWED_ORIGINS = ["http://localhost", "http://localhost:*", "http://127.0.0.1", "http://127.0.0.1:*"]


def _remove_stale_socket(path: str) -> None:
    """Removes a socket left behind by a previous run. Refuses to touch anything that is not a socket, or a socket
    that still has a live server behind it."""
    import os
    import socket
    import stat

    try:
        mode = os.lstat(path).st_mode
    except FileNotFoundError:
        return
    if not stat.S_ISSOCK(mode):
        raise SystemExit(f"{NAME}: {path} exists and is not a socket: not removing it")
    with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as s:
        try:
            s.connect(path)
        except OSError:
            os.unlink(path)       # nobody listening: stale
            return
    raise SystemExit(f"{NAME}: another server is already listening on {path}")


def serve_uds(path: str) -> None:
    """Hosted mode over a Unix socket: same app and path (/mcp) as --http, no TCP port."""
    import socket

    if not hasattr(socket, "AF_UNIX"):
        raise SystemExit(f"{NAME}: --uds needs Unix domain sockets, which this system does not provide")
    import uvicorn
    from mcp.server.transport_security import TransportSecuritySettings

    _remove_stale_socket(path)
    security = TransportSecuritySettings(enable_dns_rebinding_protection=True, allowed_hosts=UDS_ALLOWED_HOSTS,
                                         allowed_origins=UDS_ALLOWED_ORIGINS)
    app = build_app(hosted=True).streamable_http_app(streamable_http_path="/mcp", transport_security=security)
    uvicorn.run(app, uds=path, log_level="info")


def main(argv: list[str] | None = None) -> None:
    """No arguments: stdio (client on the same computer). With --http PORT: HTTP on 127.0.0.1, behind the gateway.
    With --uds PATH: the same HTTP app on a Unix socket (servers where localhost ports are shared with others)."""
    import argparse

    ap = argparse.ArgumentParser(prog=NAME)
    mode = ap.add_mutually_exclusive_group()
    mode.add_argument("--http", type=int, metavar="PORT", help="serve over HTTP on 127.0.0.1:PORT/mcp (hosted mode)")
    mode.add_argument("--uds", metavar="PATH", help="serve over HTTP on the Unix socket PATH, path /mcp (hosted mode)")
    a = ap.parse_args(argv)
    if a.uds is not None:
        serve_uds(a.uds)
    elif a.http is None:
        build_app(hosted=False).run()
    else:
        from . import proactor_fix
        proactor_fix.apply()   # Windows + Python 3.12: a 10054 used to block shutdown
        build_app(hosted=True).run("streamable-http", host="127.0.0.1", port=a.http, streamable_http_path="/mcp")
