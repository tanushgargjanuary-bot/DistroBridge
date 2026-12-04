"""Small, optional JSON configuration stored in the user's config directory."""
from __future__ import annotations

import json
import os
from pathlib import Path


def config_path() -> Path:
    base = os.environ.get("XDG_CONFIG_HOME") or str(Path.home() / ".config")
    return Path(base) / "distrobridge" / "config.json"


def load_config(path: Path | None = None) -> dict[str, object]:
    target = path or config_path()
    try:
        data = json.loads(target.read_text(encoding="utf-8"))
    except FileNotFoundError:
        return {}
    except (OSError, json.JSONDecodeError) as exc:
        raise ValueError(f"Cannot read DistroBridge config {target}: {exc}") from exc
    if not isinstance(data, dict):
        raise ValueError("DistroBridge config must contain a JSON object")
    return data
