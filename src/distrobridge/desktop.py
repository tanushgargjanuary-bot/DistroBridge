"""Safe XDG desktop-entry and launcher-wrapper management."""
from __future__ import annotations

import os
import re
import shlex
import shutil
import sys
import tempfile
import xml.etree.ElementTree as ET
from pathlib import Path

from distrobridge.registry import Application, data_home


def _managed_dirs() -> tuple[Path, Path, Path]:
    root = data_home() / "distrobridge"
    applications = data_home() / "applications"
    icons = root / "icons"
    launchers = root / "launchers"
    for directory in (root, applications, icons, launchers):
        directory.mkdir(parents=True, exist_ok=True, mode=0o700)
        if directory.is_symlink() or not directory.is_dir():
            raise ValueError(f"Unsafe DistroBridge desktop integration directory: {directory}")
    return applications, icons, launchers


def _atomic_write(path: Path, content: str, mode: int) -> None:
    if path.is_symlink():
        raise ValueError(f"Refusing to replace symlink: {path}")
    fd, temporary = tempfile.mkstemp(prefix=f".{path.name}-", dir=path.parent)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as stream:
            stream.write(content)
            stream.flush()
            os.fsync(stream.fileno())
        os.chmod(temporary, mode)
        os.replace(temporary, path)
    finally:
        try:
            os.unlink(temporary)
        except FileNotFoundError:
            pass


def _desktop_value(value: str) -> str:
    return (
        value.replace("\\", "\\\\")
        .replace("\n", "\\n")
        .replace("\r", "\\r")
        .replace("\t", "\\t")
    )


def _exec_argument(value: str) -> str:
    escaped = (
        value.replace("\\", "\\\\")
        .replace('"', '\\"')
        .replace("`", "\\`")
        .replace("$", "\\$")
        .replace("%", "%%")
    )
    return f'"{escaped}"'


def _validate_icon(path: Path) -> None:
    if path.suffix.lower() == ".png":
        with path.open("rb") as stream:
            if stream.read(8) != b"\x89PNG\r\n\x1a\n":
                raise ValueError("Icon file does not contain a valid PNG signature")
        return
    raw = path.read_text(encoding="utf-8")
    if "<!DOCTYPE" in raw.upper() or "<!ENTITY" in raw.upper():
        raise ValueError("SVG icons must not declare document types or entities")
    try:
        root = ET.fromstring(raw)
    except ET.ParseError as exc:
        raise ValueError(f"Invalid SVG icon: {exc}") from exc
    if root.tag.rsplit("}", 1)[-1].lower() != "svg":
        raise ValueError("SVG icon must have an svg root element")
    for element in root.iter():
        tag = element.tag.rsplit("}", 1)[-1].lower()
        if tag in {"script", "foreignobject"}:
            raise ValueError("SVG icons must not contain scripts or foreign content")
        for key, value in element.attrib.items():
            attribute = key.rsplit("}", 1)[-1].lower()
            if attribute.startswith("on") or "javascript:" in value.lower():
                raise ValueError("SVG icons must not contain executable event handlers or scripts")
            if attribute in {"href", "src"} and value and not value.startswith("#"):
                raise ValueError("SVG icons must not reference external resources")
            if re.search(r"url\(\s*(?!#)", value, re.IGNORECASE):
                raise ValueError("SVG icons must not load external style resources")
        if element.text and ("@import" in element.text.lower() or re.search(r"url\(\s*(?!#)", element.text, re.IGNORECASE)):
            raise ValueError("SVG icons must not load external style resources")


def _copy_icon(source: str | None, destination: Path) -> str | None:
    if source is None:
        return None
    original = Path(source).expanduser()
    if original.is_symlink():
        raise ValueError("Icon source must not be a symbolic link")
    resolved = original.resolve(strict=True)
    if not resolved.is_file() or resolved.suffix.lower() not in {".png", ".svg"}:
        raise ValueError("Icon must be a regular PNG or SVG file")
    if resolved.stat().st_size > 8 * 1024 * 1024:
        raise ValueError("Icon exceeds the 8 MiB size limit")
    _validate_icon(resolved)
    target = destination.with_suffix(resolved.suffix.lower())
    owner_file = target.with_suffix(target.suffix + ".owner")
    if target.is_symlink() or owner_file.is_symlink():
        raise ValueError(f"Refusing to replace symlinked icon asset: {target}")
    expected_owner = f"X-DistroBridge-Managed=true\nX-DistroBridge-Id={destination.name}\n"
    if owner_file.exists() and (
        not owner_file.is_file() or owner_file.read_text(encoding="utf-8") != expected_owner
    ):
        raise PermissionError(f"Icon ownership marker does not match: {target}")
    if target.exists():
        if not target.is_file():
            raise ValueError(f"Managed icon path is not a regular file: {target}")
        if not owner_file.is_file():
            raise FileExistsError(f"Refusing to overwrite an icon not owned by DistroBridge: {target}")
        if target.resolve() == resolved:
            return str(target)
    fd, temporary = tempfile.mkstemp(prefix=f".{target.name}-", dir=target.parent)
    try:
        with os.fdopen(fd, "wb") as output, resolved.open("rb") as input_file:
            shutil.copyfileobj(input_file, output, length=64 * 1024)
            output.flush()
            os.fsync(output.fileno())
        os.chmod(temporary, 0o644)
        os.replace(temporary, target)
    finally:
        try:
            os.unlink(temporary)
        except FileNotFoundError:
            pass
    _atomic_write(owner_file, f"X-DistroBridge-Managed=true\\nX-DistroBridge-Id={destination.name}\\n", 0o600)
    return str(target)


def install_desktop_entry(
    app: Application,
    *,
    launcher_python: str | None = None,
    icon_source: str | None = None,
) -> tuple[str, str | None]:
    applications, icons, launchers = _managed_dirs()
    desktop_path = applications / f"{app.app_id}.desktop"
    wrapper_path = launchers / app.app_id
    if desktop_path.is_symlink():
        raise ValueError(f"Refusing to overwrite symlinked desktop entry: {desktop_path}")
    if desktop_path.exists():
        existing_entry = desktop_path.read_text(encoding="utf-8")
        if "X-DistroBridge-Managed=true" not in existing_entry or f"X-DistroBridge-Id={app.app_id}" not in existing_entry:
            raise FileExistsError(f"Refusing to overwrite an unrelated desktop entry: {desktop_path}")
    if wrapper_path.is_symlink():
        raise ValueError(f"Refusing to overwrite symlinked launcher: {wrapper_path}")
    if wrapper_path.exists():
        existing_wrapper = wrapper_path.read_text(encoding="utf-8")
        if "# X-DistroBridge-Managed=true" not in existing_wrapper or f"# X-DistroBridge-Id={app.app_id}" not in existing_wrapper:
            raise FileExistsError(f"Refusing to overwrite an unrelated launcher: {wrapper_path}")

    python_executable = str(Path(launcher_python or sys.executable).resolve(strict=True))
    module_root = str(Path(__file__).resolve().parent.parent)
    wrapper = (
        "#!/bin/sh\n"
        "# X-DistroBridge-Managed=true\n"
        f"# X-DistroBridge-Id={app.app_id}\n"
        f"export PYTHONPATH={shlex.quote(module_root)}${{PYTHONPATH:+\":$PYTHONPATH\"}}\n"
        f"exec {shlex.quote(python_executable)} -m distrobridge apps launch "
        f"{shlex.quote(app.app_id)} \"$@\"\n"
    )
    icon_path = _copy_icon(icon_source, icons / app.app_id)
    _atomic_write(wrapper_path, wrapper, 0o755)
    fields = [
        "[Desktop Entry]",
        "Type=Application",
        f"Name={_desktop_value(app.name)}",
        f"Exec={_exec_argument(str(wrapper_path))}",
        f"Terminal={'true' if app.terminal else 'false'}",
        "Categories=Utility;",
        "X-DistroBridge-Managed=true",
        f"X-DistroBridge-Id={app.app_id}",
    ]
    if icon_path:
        fields.append(f"Icon={_desktop_value(icon_path)}")
    _atomic_write(desktop_path, "\n".join(fields) + "\n", 0o644)
    return str(desktop_path), icon_path


def remove_desktop_entry(app: Application) -> None:
    applications, icons, launchers = _managed_dirs()
    desktop_path = applications / f"{app.app_id}.desktop"
    wrapper_path = launchers / app.app_id
    if desktop_path.is_symlink():
        raise PermissionError(f"Refusing to remove a symlinked desktop entry: {desktop_path}")
    if desktop_path.exists():
        existing_entry = desktop_path.read_text(encoding="utf-8")
        if "X-DistroBridge-Managed=true" not in existing_entry or f"X-DistroBridge-Id={app.app_id}" not in existing_entry:
            raise PermissionError(f"Refusing to remove a desktop entry not owned by DistroBridge: {desktop_path}")
        desktop_path.unlink()
    if wrapper_path.is_symlink():
        raise PermissionError(f"Refusing to remove a symlinked launcher: {wrapper_path}")
    if wrapper_path.exists():
        existing_wrapper = wrapper_path.read_text(encoding="utf-8")
        if "# X-DistroBridge-Managed=true" not in existing_wrapper or f"# X-DistroBridge-Id={app.app_id}" not in existing_wrapper:
            raise PermissionError(f"Refusing to remove a launcher not owned by DistroBridge: {wrapper_path}")
        wrapper_path.unlink()
    if app.icon_path:
        icon_path = Path(app.icon_path)
        expected_parent = icons.resolve()
        if icon_path.parent.resolve() != expected_parent or icon_path.name not in {
            f"{app.app_id}.png", f"{app.app_id}.svg"
        }:
            raise PermissionError("Registered icon path is outside the DistroBridge icon directory")
        owner_file = icon_path.with_suffix(icon_path.suffix + ".owner")
        if icon_path.is_symlink() or owner_file.is_symlink():
            raise PermissionError("Refusing to remove a symlinked icon asset")
        if icon_path.exists():
            if not owner_file.is_file():
                raise PermissionError("Refusing to remove an icon without DistroBridge ownership metadata")
            owner = owner_file.read_text(encoding="utf-8")
            if owner != f"X-DistroBridge-Managed=true\nX-DistroBridge-Id={app.app_id}\n":
                raise PermissionError("Icon ownership metadata does not match the application")
            icon_path.unlink()
            owner_file.unlink()
