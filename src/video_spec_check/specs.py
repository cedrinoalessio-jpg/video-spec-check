"""Platform video requirements: the bundled platforms.json, optionally extended by a JSON file
named in VIDEO_SPEC_CHECK_SPECS (its entries replace or add platforms)."""
from __future__ import annotations

import json
import os
import re
from importlib import resources
from pathlib import Path
from typing import Any

ENV_SPECS = "VIDEO_SPEC_CHECK_SPECS"

ALIASES = {
    "shorts": "youtube_shorts",
    "yt_shorts": "youtube_shorts",
    "instagram_reels": "reels",
    "ig_reels": "reels",
    "instagram": "instagram_feed",
    "twitter": "x",
    "yt": "youtube",
}


class UnknownPlatform(ValueError):
    def __init__(self, name: str, available: list[str]):
        self.available = available
        super().__init__(f"Unknown platform '{name}'. Available: {', '.join(available)}.")


def normalize(name: str) -> str:
    key = re.sub(r"[\s\-]+", "_", (name or "").strip().lower())
    return ALIASES.get(key, key)


def load_specs() -> tuple[dict[str, dict[str, Any]], str | None]:
    """Returns (requirements by platform, warning or None)."""
    text = resources.files(__package__).joinpath("platforms.json").read_text(encoding="utf-8")
    data = {k: v for k, v in json.loads(text).items() if not k.startswith("_")}
    warning = None
    extra = os.environ.get(ENV_SPECS, "").strip()
    if extra:
        try:
            added = json.loads(Path(extra).expanduser().read_text(encoding="utf-8"))
            if not isinstance(added, dict):
                raise ValueError("the file must contain a JSON object")
            for key, value in added.items():
                if key.startswith("_") or not isinstance(value, dict):
                    continue
                key = normalize(key)
                data[key] = {**data.get(key, {}), **value}
        except (OSError, ValueError) as e:
            warning = f"{ENV_SPECS} ignored: {e}"
    return data, warning


def find_platform(name: str) -> tuple[str, dict[str, Any], str | None]:
    data, warning = load_specs()
    key = normalize(name)
    if key not in data:
        raise UnknownPlatform(name, sorted(data))
    return key, data[key], warning
