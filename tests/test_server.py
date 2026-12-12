import asyncio
import json
import socket
import subprocess
import sys
import time
import urllib.request
from pathlib import Path

import pytest

from video_spec_check.metadata import FFPROBE_COMMAND
from video_spec_check.server import build_app

FIX = Path(__file__).parent / "fixtures"
HOSTED_TOOLS = {"platform_specs", "check_metadata", "fix_command_from_metadata"}
LOCAL_ONLY = {"check_file", "fix_command_for_file"}


def _names(app):
    return {t.name for t in asyncio.run(app.list_tools())}


def _call(app, name, args):
    r = asyncio.run(app.call_tool(name, args))
    return json.loads(r.content[0].text)


def test_tools_by_mode():
    assert _names(build_app(hosted=True)) == HOSTED_TOOLS
    assert _names(build_app(hosted=False)) == HOSTED_TOOLS | LOCAL_ONLY


def test_descriptions_are_english_and_mention_ffprobe():
    tools = {t.name: t for t in asyncio.run(build_app(hosted=True).list_tools())}
    assert FFPROBE_COMMAND in tools["check_metadata"].description
    assert "piattaforma" not in json.dumps([t.description for t in tools.values()])


def test_hosted_mode_never_imports_local_file():
    code = ("import sys; from video_spec_check.server import build_app; build_app(hosted=True); "
            "print('video_spec_check.local_file' in sys.modules, 'imageio_ffmpeg' in sys.modules)")
    out = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, check=True).stdout
    assert out.strip() == "False False"


def test_platform_specs_and_unknown():
    app = build_app(hosted=True)
    assert _call(app, "platform_specs", {"platform": "Shorts"})["platform"] == "youtube_shorts"
    r = _call(app, "platform_specs", {"platform": "myspace"})
    assert "Unknown platform" in r["error"] and "tiktok" in r["available_platforms"]


def test_check_metadata_with_ffprobe_string():
    app = build_app(hosted=True)
    r = _call(app, "check_metadata", {"platform": "youtube", "ffprobe_json": (FIX / "landscape_h264.json").read_text()})
    # landscape_h264: 1920x1080, h264, aac, 29.97 fps, 2 s, mov/mp4, a few KB: all within YouTube's limits
    assert r["compliant"] is True and r["differences"] == [] and r["not_verified"] == []
    assert r["platform"] == "youtube" and r["video"]["fps"] == 29.97


def test_check_metadata_with_ffprobe_object_and_rotation():
    app = build_app(hosted=True)
    probe = json.loads((FIX / "rotated_90.json").read_text())
    r = _call(app, "check_metadata", {"platform": "tiktok", "ffprobe_json": probe})
    assert r["video"]["width"] == 1080 and r["video"]["height"] == 1920
    assert "aspect_ratio" not in {d["field"] for d in r["differences"]}


def test_check_metadata_with_fields_and_not_verified():
    app = build_app(hosted=True)
    r = _call(app, "check_metadata", {"platform": "reels", "width": 1080, "height": 1920, "video_codec": "h264"})
    assert r["compliant"] is False and r["not_verified"] == ["duration", "fps", "container", "size"]


@pytest.mark.parametrize("args,words", [
    ({"platform": "reels"}, "ffprobe -v quiet"),
    ({"platform": "reels", "ffprobe_json": "{}", "width": 10, "height": 10}, "not both"),
    ({"platform": "reels", "ffprobe_json": "garbage"}, "not valid JSON"),
    ({"platform": "reels", "width": -3, "height": 10}, "width"),
    ({"platform": "nope", "width": 10, "height": 10}, "Unknown platform"),
])
def test_check_metadata_errors_are_messages_not_tracebacks(args, words):
    r = _call(build_app(hosted=True), "check_metadata", args)
    assert set(r) >= {"error"} and words in r["error"]


def test_fix_command_from_metadata():
    app = build_app(hosted=True)
    r = _call(app, "fix_command_from_metadata", {"platform": "reels", "input_name": "my clip.mov",
                                                 "width": 320, "height": 240, "fps": 10, "duration_s": 2})
    assert r["executed"] is False and r["command"].startswith('ffmpeg -i "my clip.mov"')
    assert "fps=23" in r["command"] and r["differences"]


def test_fix_command_rejects_bad_input_name():
    r = _call(build_app(hosted=True), "fix_command_from_metadata",
              {"platform": "reels", "input_name": "a\nrm -rf x", "width": 10, "height": 10})
    assert "input_name" in r["error"]


@pytest.mark.parametrize("name", ["$(x).mp4", "-rf.mp4", "dir/", "a;b.mp4"])
def test_fix_command_shell_dangerous_names_are_errors(name):
    r = _call(build_app(hosted=True), "fix_command_from_metadata",
              {"platform": "reels", "input_name": name, "width": 10, "height": 10})
    assert "input_name" in r["error"] and "command" not in r


def test_fix_command_for_file_dangerous_path_is_error_not_traceback():
    r = _call(build_app(hosted=False), "fix_command_for_file", {"path": "missing$(x).mp4", "platform": "reels"})
    assert "error" in r and "input_name" in r["error"] and "command" not in r


def test_unknown_home_user_path_is_message_not_traceback():
    app = build_app(hosted=False)
    assert "Invalid file path" in _call(app, "check_file", {"path": "~no_such_user_xyz/a.mp4"})["error"]
    r = _call(app, "fix_command_for_file", {"path": "~no_such_user_xyz/a.mp4", "platform": "reels"})
    assert "Invalid file path" in r["warning"] and r["executed"] is False


def test_local_tools(tmp_path):
    import imageio_ffmpeg
    v = tmp_path / "v.mp4"
    subprocess.run([imageio_ffmpeg.get_ffmpeg_exe(), "-hide_banner", "-loglevel", "error", "-y", "-f", "lavfi",
                    "-i", "testsrc=size=320x240:rate=10:duration=2", "-c:v", "mpeg4", str(v)], check=True)
    app = build_app(hosted=False)
    r = _call(app, "check_file", {"path": str(v), "platform": "youtube_shorts"})
    assert r["compliant"] is False and {"aspect_ratio", "resolution", "fps", "video_codec"} <= {d["field"] for d in r["differences"]}
    assert "differences" not in _call(app, "check_file", {"path": str(v)})
    r = _call(app, "fix_command_for_file", {"path": "missing.mp4", "platform": "reels"})
    assert "warning" in r and r["command"].startswith("ffmpeg -i missing.mp4") and r["executed"] is False
    assert ".." not in r["warning"]
    assert not (tmp_path / "v_reels.mp4").exists()


def _free_port():
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def _post(url, body, session=None):
    h = {"Content-Type": "application/json", "Accept": "application/json, text/event-stream",
         "MCP-Protocol-Version": "2025-06-18"}
    if session:
        h["Mcp-Session-Id"] = session
    req = urllib.request.Request(url, data=json.dumps(body).encode(), headers=h, method="POST")
    with urllib.request.urlopen(req, timeout=10) as r:
        text = r.read().decode()
        sid = r.headers.get("mcp-session-id")
    data = [l[5:].strip() for l in text.splitlines() if l.startswith("data:")]
    return (json.loads(data[-1]) if data else (json.loads(text) if text.strip() else None)), sid


def test_http_mode_serves_only_hosted_tools():
    port = _free_port()
    p = subprocess.Popen([sys.executable, "-m", "video_spec_check", "--http", str(port)],
                         stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    url = f"http://127.0.0.1:{port}/mcp"
    try:
        for _ in range(50):
            try:
                init, sid = _post(url, {"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {
                    "protocolVersion": "2025-06-18", "capabilities": {}, "clientInfo": {"name": "test", "version": "1"}}})
                break
            except OSError:
                time.sleep(0.2)
        else:
            pytest.fail("the server did not start")
        assert init["result"]["serverInfo"]["name"] == "video-spec-check"
        _post(url, {"jsonrpc": "2.0", "method": "notifications/initialized"}, sid)
        tools, _ = _post(url, {"jsonrpc": "2.0", "id": 2, "method": "tools/list"}, sid)
        assert {t["name"] for t in tools["result"]["tools"]} == HOSTED_TOOLS
    finally:
        p.terminate()
        p.wait(timeout=10)


def test_fix_command_does_not_claim_compliance_when_data_is_missing():
    # Only the size is known: duration, fps, codecs, container and file size were not verified.
    args = {"platform": "tiktok", "width": 1080, "height": 1920}
    app = build_app(hosted=True)
    checked = _call(app, "check_metadata", args)
    r = _call(app, "fix_command_from_metadata", args)
    assert checked["compliant"] is False and checked["not_verified"]
    assert r["already_compliant"] is False
    assert r["not_verified"] == checked["not_verified"]
    assert not any("already compliant" in n for n in r["notes"])
    assert "not be verified" in r["notes"][0]


def test_fix_command_already_compliant_when_everything_was_verified():
    probe = json.loads((FIX / "landscape_h264.json").read_text())
    app = build_app(hosted=True)
    assert _call(app, "check_metadata", {"platform": "youtube", "ffprobe_json": probe})["compliant"] is True
    r = _call(app, "fix_command_from_metadata", {"platform": "youtube", "ffprobe_json": probe})
    assert r["already_compliant"] is True and r["not_verified"] == []
    assert r["notes"][0].startswith("The video is already compliant")


# --- --uds: the hosted app on a Unix socket ----------------------------------------------------------------------

needs_af_unix = pytest.mark.skipif(not hasattr(socket, "AF_UNIX"), reason="no Unix domain sockets (Windows)")


def test_uds_and_http_are_mutually_exclusive():
    from video_spec_check.server import main
    with pytest.raises(SystemExit) as e:
        main(["--http", "8000", "--uds", "x.sock"])
    assert e.value.code == 2


@pytest.mark.skipif(hasattr(socket, "AF_UNIX"), reason="Unix domain sockets are available here")
def test_uds_without_af_unix_fails_clearly():
    from video_spec_check.server import main
    with pytest.raises(SystemExit) as e:
        main(["--uds", "x.sock"])
    assert "Unix domain sockets" in str(e.value.code)


def _short_dir():
    import tempfile
    return Path(tempfile.mkdtemp(prefix="vsc"))       # socket paths are limited to ~100 characters


@needs_af_unix
def test_uds_refuses_to_remove_a_regular_file():
    from video_spec_check.server import _remove_stale_socket
    f = _short_dir() / "not-a-socket"
    f.write_text("keep me")
    with pytest.raises(SystemExit, match="not a socket"):
        _remove_stale_socket(str(f))
    assert f.read_text() == "keep me"


@needs_af_unix
def test_uds_refuses_to_steal_a_live_socket():
    from video_spec_check.server import _remove_stale_socket
    path = str(_short_dir() / "live.sock")
    with socket.socket(socket.AF_UNIX) as s:
        s.bind(path)
        s.listen(1)
        with pytest.raises(SystemExit, match="already listening"):
            _remove_stale_socket(path)


@needs_af_unix
def test_uds_mode_removes_stale_socket_and_serves_hosted_tools():
    import httpx2 as httpx

    path = _short_dir() / "vsc.sock"
    stale = socket.socket(socket.AF_UNIX)
    stale.bind(str(path))
    stale.close()                                   # the file stays, nobody listens: a stale socket
    p = subprocess.Popen([sys.executable, "-m", "video_spec_check", "--uds", str(path)],
                         stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    h = {"Content-Type": "application/json", "Accept": "application/json, text/event-stream",
         "MCP-Protocol-Version": "2025-06-18"}

    def post(client, body, session=None, **extra):
        r = client.post("http://localhost/mcp", json=body, headers={**h, **({"Mcp-Session-Id": session} if session else {}),
                                                                     **extra})
        data = [l[5:].strip() for l in r.text.splitlines() if l.startswith("data:")]
        return r, (json.loads(data[-1]) if data else None)
    try:
        with httpx.Client(transport=httpx.HTTPTransport(uds=str(path)), timeout=10) as c:
            init = {"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {
                "protocolVersion": "2025-06-18", "capabilities": {}, "clientInfo": {"name": "test", "version": "1"}}}
            for _ in range(100):
                try:
                    r, body = post(c, init)
                    break
                except httpx.TransportError:
                    time.sleep(0.1)
            else:
                pytest.fail("the server did not start")
            assert body["result"]["serverInfo"]["name"] == "video-spec-check"
            sid = r.headers["mcp-session-id"]
            post(c, {"jsonrpc": "2.0", "method": "notifications/initialized"}, sid)
            _, tools = post(c, {"jsonrpc": "2.0", "id": 2, "method": "tools/list"}, sid)
            assert {t["name"] for t in tools["result"]["tools"]} == HOSTED_TOOLS
            # the DNS rebinding check is still on: a foreign Host is refused
            r, _ = post(c, init, Host="evil.example")
            assert r.status_code >= 400
    finally:
        p.terminate()
        p.wait(timeout=10)
