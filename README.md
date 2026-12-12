# video-spec-check

MCP server that checks whether a video is ready for **TikTok, Instagram Reels, Instagram feed, YouTube Shorts, YouTube and X**: resolution, aspect ratio, duration, fps, video and audio codecs, container and size. It lists what is off and proposes the ffmpeg command to fix it — **it never runs it**.

Requirements are indicative, collected from the platforms' public guides: check the official guides before publishing.

## Two ways to use it

**Hosted** (no install): your agent runs `ffprobe` on the video and sends us only its output — the video never leaves your computer. See the [product page](https://grinchdevil86.alwaysdata.net/products/video-spec-check) for your API key and the `claude mcp add` command.

To run the hosted mode yourself behind a gateway: `video-spec-check --http PORT` (HTTP on 127.0.0.1:PORT/mcp) or `video-spec-check --uds PATH` (the same HTTP app on a Unix socket; Linux/macOS only).

**Local** (free, stdio): also reads video files directly, with the ffmpeg bundled in `imageio-ffmpeg` (the `local` extra; the hosted mode does not install it). Without the extra (for example when installed from the MCP registry) it uses `ffmpeg` from your PATH; if there is none, the file tools say so and the metadata tools keep working.

Install it from PyPI with [uv](https://docs.astral.sh/uv/) — in Claude Code:

```bash
claude mcp add video-spec-check -- uvx --from "video-spec-check[local]" video-spec-check
```

## Tools

| Tool | Modes | What it does |
|---|---|---|
| `platform_specs` | both | A platform's video requirements. |
| `check_metadata` | both | Checks the video from `ffprobe` output (preferred) or separate fields. Returns `compliant`, `differences` and `not_verified`. |
| `fix_command_from_metadata` | both | The ffmpeg command that makes the video compliant. Not run. |
| `check_file` | local | Like `check_metadata`, reading a file on your computer. |
| `fix_command_for_file` | local | Like `fix_command_from_metadata`, reading a file on your computer. |

The ffprobe command to run (it asks only for the technical fields the check reads: no file name, no location or other tags):

```bash
ffprobe -v quiet -print_format json -show_entries format=format_name,duration,size:stream=codec_type,codec_name,width,height,avg_frame_rate,r_frame_rate,duration:stream_disposition=attached_pic:stream_tags=rotate:stream_side_data=rotation clip.mp4
```

Platforms: `tiktok`, `youtube_shorts`, `reels`, `instagram_feed`, `youtube`, `x` (aliases such as `shorts`, `instagram_reels`, `twitter` work too).

## Settings (local mode)

- `VIDEO_SPEC_CHECK_SPECS`: path of a JSON file whose entries replace or add platforms.
- `VIDEO_SPEC_CHECK_DIR`: folder where relative file paths are looked up.

## License

MIT

<!-- mcp-name: io.github.cedrinoalessio-jpg/video-spec-check -->
