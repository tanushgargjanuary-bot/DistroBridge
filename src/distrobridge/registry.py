"""Persistent, validated application registry using XDG data directories."""
from __future__ import annotations

import json
import os
import re
import tempfile
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any

SCHEMA_VERSION = 1
APP_ID_RE = re.compile(r"^[a-z0-9][a-z0-9._-]{0,79}$")


@dataclass(frozen=True)
class Application:
    app_id: str
    name: str
    backend: str
    artifact_path: str | None = None
    environment: str | None = None
    environment_family: str | None = None
    executable: str | None = None
    arguments: tuple[str, ...] = ()
    working_directory: str | None = None
    icon_path: str | None = None
    icon_source: str | None = None
    desktop_entry: str | None = None
    installed: bool = True
    terminal: bool = False
    metadata: dict[str, str] = field(default_factory=dict)


def data_home() -> Path:
    raw = os.environ.get("XDG_DATA_HOME")
    candidate = Path(raw).expanduser() if raw else None
    if candidate is not None and candidate.is_absolute():
        return candidate
    return Path.home() / ".local" / "share"


def registry_path() -> Path:
    return data_home() / "distrobridge" / "apps.json"


def _validate_app_id(app_id: str) -> None:
    if not isinstance(app_id, str) or not APP_ID_RE.fullmatch(app_id):
        raise ValueError("Application ID must match [a-z0-9][a-z0-9._-]{0,79}")


def _validate_record(raw: Any) -> Application:
    if not isinstance(raw, dict):
        raise TypeError("Application registry entry must be an object")
    required = {"app_id", "name", "backend"}
    if not required.issubset(raw):
        raise ValueError("Application registry entry is missing required fields")
    app_id, name, backend = raw["app_id"], raw["name"], raw["backend"]
    _validate_app_id(app_id)
    if not isinstance(name, str) or not name.strip() or any(ord(ch) < 32 for ch in name):
        raise ValueError("Application name must be non-empty and contain no control characters")
    if backend not in {"native", "container"}:
        raise ValueError("Application backend must be native or container")

    string_fields = ("artifact_path", "environment", "environment_family", "executable", "working_directory", "icon_path", "icon_source", "desktop_entry")
    for field_name in string_fields:
        if raw.get(field_name) is not None and not isinstance(raw[field_name], str):
            raise TypeError(f"Application {field_name} must be a string or null")
        if isinstance(raw.get(field_name), str) and "\\x00" in raw[field_name]:
            raise ValueError(f"Application {field_name} cannot contain NUL bytes")
    arguments = raw.get("arguments", [])
    if not isinstance(arguments, (list, tuple)) or not all(
        isinstance(item, str) and "\\x00" not in item for item in arguments
    ):
        raise ValueError("Application arguments must be strings without NUL bytes")
    metadata = raw.get("metadata", {})
    if metadata is None:
        metadata = {}
    if not isinstance(metadata, dict) or not all(
        isinstance(key, str) and isinstance(value, str) for key, value in metadata.items()
    ):
        raise ValueError("Application metadata must contain string keys and values")
    installed = raw.get("installed", True)
    terminal = raw.get("terminal", False)
    if not isinstance(installed, bool) or not isinstance(terminal, bool):
        raise TypeError("Application installed and terminal fields must be boolean")

    environment_family = raw.get("environment_family")
    if backend == "native":
        if environment_family is not None:
            raise ValueError("Native applications cannot declare a container environment family")
        if not raw.get("artifact_path"):
            raise ValueError("Native applications require artifact_path")
        if not Path(raw["artifact_path"]).is_absolute():
            raise ValueError("Native artifact_path must be absolute")
    else:
        environment_family = "debian" if environment_family is None else environment_family
        if environment_family not in {"debian", "fedora"}:
            raise ValueError("Container environment family must be debian or fedora")
        if not raw.get("environment") or not raw.get("executable"):
            raise ValueError("Container applications require environment and executable")
        executable = Path(raw["executable"])
        if (
            not executable.is_absolute()
            or ".." in executable.parts
            or not str(executable).startswith(("/usr/bin/", "/usr/games/", "/opt/"))
        ):
            raise ValueError("Container executable must be under an allowed absolute application directory")
    if raw.get("working_directory") is not None:
        working_directory = Path(raw["working_directory"])
        if not working_directory.is_absolute() or (backend == "container" and ".." in working_directory.parts):
            raise ValueError("Application working_directory must be a safe absolute path")
    for field_name in ("icon_path", "icon_source", "desktop_entry"):
        if raw.get(field_name) is not None and not Path(raw[field_name]).is_absolute():
            raise ValueError(f"Application {field_name} must be an absolute path")
    return Application(
        app_id=app_id, name=name, backend=backend,
        artifact_path=raw.get("artifact_path"),
        environment=raw.get("environment"),
        environment_family=environment_family,
        executable=raw.get("executable"),
        arguments=tuple(arguments),
        working_directory=raw.get("working_directory"),
        icon_path=raw.get("icon_path"),
        icon_source=raw.get("icon_source"),
        desktop_entry=raw.get("desktop_entry"),
        installed=installed,
        terminal=terminal,
        metadata=dict(metadata),
    )


def _safe_registry_directory(path: Path) -> None:
    path.mkdir(parents=True, exist_ok=True, mode=0o700)
    if path.is_symlink() or not path.is_dir():
        raise ValueError(f"Unsafe DistroBridge registry directory: {path}")


def load_registry(path: Path | None = None) -> dict[str, Application]:
    target = path or registry_path()
    try:
        if target.is_symlink():
            raise ValueError("Refusing to read a symlinked application registry")
        payload = json.loads(target.read_text(encoding="utf-8"))
    except FileNotFoundError:
        return {}
    except json.JSONDecodeError as exc:
        raise ValueError(f"Application registry is malformed; preserved at {target}: {exc}") from exc
    except OSError as exc:
        raise ValueError(f"Cannot read application registry {target}: {exc}") from exc

    if (
        not isinstance(payload, dict)
        or type(payload.get("schema_version")) is not int
        or payload.get("schema_version") != SCHEMA_VERSION
    ):
        raise ValueError("Unsupported or malformed application registry schema")
    entries = payload.get("applications")
    if not isinstance(entries, dict):
        raise TypeError("Application registry applications field must be an object")
    result: dict[str, Application] = {}
    for key, value in entries.items():
        app = _validate_record(value)
        if key != app.app_id or key in result:
            raise ValueError("Application registry key does not match its application ID")
        result[key] = app
    return result


def save_registry(applications: dict[str, Application], path: Path | None = None) -> Path:
    target = path or registry_path()
    _safe_registry_directory(target.parent)
    if target.is_symlink():
        raise ValueError("Refusing to replace a symlinked application registry")
    load_registry(target)
    normalized: dict[str, dict[str, object]] = {}
    for key, value in applications.items():
        app = _validate_record(asdict(value))
        if key != app.app_id or key in normalized:
            raise ValueError("Application registry key does not match its application ID")
        normalized[key] = asdict(app)
        normalized[key]["arguments"] = list(app.arguments)

    payload = {"schema_version": SCHEMA_VERSION, "applications": normalized}
    fd, temporary = tempfile.mkstemp(prefix=".apps-", suffix=".tmp", dir=target.parent)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as stream:
            json.dump(payload, stream, indent=2, ensure_ascii=False)
            stream.write("\n")
            stream.flush()
            os.fsync(stream.fileno())
        os.chmod(temporary, 0o600)
        os.replace(temporary, target)
        directory_fd = os.open(target.parent, os.O_RDONLY)
        try:
            os.fsync(directory_fd)
        finally:
            os.close(directory_fd)
    finally:
        try:
            os.unlink(temporary)
        except FileNotFoundError:
            pass
    return target


def register_application(application: Application, path: Path | None = None) -> None:
    app = _validate_record(asdict(application))
    applications = load_registry(path)
    if app.app_id in applications:
        raise FileExistsError(f"Application ID already registered: {app.app_id}")
    applications[app.app_id] = app
    save_registry(applications, path)


def get_application(app_id: str, path: Path | None = None) -> Application:
    _validate_app_id(app_id)
    try:
        return load_registry(path)[app_id]
    except KeyError as exc:
        raise FileNotFoundError(f"No registered application: {app_id}") from exc


def unregister_application(app_id: str, path: Path | None = None) -> Application:
    _validate_app_id(app_id)
    applications = load_registry(path)
    try:
        removed = applications.pop(app_id)
    except KeyError as exc:
        raise FileNotFoundError(f"No registered application: {app_id}") from exc
    save_registry(applications, path)
    return removed
