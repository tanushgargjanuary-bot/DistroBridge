"""Conservative application artifact detection. Never executes inspected files."""
from __future__ import annotations

import zipfile
from dataclasses import dataclass
from pathlib import Path


@dataclass(frozen=True)
class Detection:
    format: str
    confidence: str
    details: str


def detect_file(path: str | Path) -> Detection:
    target = Path(path).expanduser()
    if not target.exists():
        raise FileNotFoundError(target)
    if not target.is_file():
        raise IsADirectoryError(target)

    suffix = target.suffix.lower()
    with target.open("rb") as stream:
        header = stream.read(64)

    if suffix == ".rpm":
        valid = header.startswith(b"\\xed\\xab\\xee\\xdb")
        details = "RPM package" if valid else "Invalid RPM signature"
        return Detection("rpm" if valid else "unknown", "high" if valid else "low", details)

    if suffix == ".deb":
        valid = header.startswith(b"!<arch>\n")
        details = (
            "Debian ar archive signature; inspect control metadata separately"
            if valid else "Invalid .deb archive signature"
        )
        return Detection("deb" if valid else "unknown", "high" if valid else "low", details)

    if suffix == ".jar":
        valid = zipfile.is_zipfile(target)
        details = "Java ZIP archive" if valid else "Invalid JAR/ZIP archive"
        return Detection("jar" if valid else "unknown", "high" if valid else "low", details)

    if suffix == ".rpm":
        valid = header.startswith(b"\xed\xab\xee\xdb")
        details = "RPM package" if valid else "Invalid RPM signature"
        return Detection("rpm" if valid else "unknown", "high" if valid else "low", details)

    if suffix == ".appimage":
        valid_elf = header.startswith(b"\x7fELF")
        marker = header[8:11] if len(header) >= 11 else b""
        if valid_elf and marker in (b"AI\x01", b"AI\x02"):
            return Detection("appimage", "high", f"AppImage type {marker[2]} signature detected")
        if valid_elf:
            return Detection(
                "appimage", "medium",
                "ELF with .AppImage extension; AppImage marker not confirmed",
            )
        return Detection("unknown", "low", "AppImage extension but not an ELF executable")

    if suffix in {".sh", ".bash"}:
        return Detection(
            "shell-script", "medium",
            "Shell script extension; not executed during inspection",
        )
    if header.startswith(b"\x7fELF"):
        return Detection("elf", "high", "ELF executable or shared object")
    return Detection("unknown", "low", "No supported signature or extension found")
