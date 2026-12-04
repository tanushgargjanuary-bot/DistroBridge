"""Conservative application format detection.

Detection never executes the supplied file. It uses file names and a small
number of magic-byte checks only.
"""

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
    """Identify a supported Linux application artifact without executing it."""
    target = Path(path).expanduser()
    if not target.exists():
        raise FileNotFoundError(target)
    if not target.is_file():
        raise IsADirectoryError(target)

    name = target.name.lower()
    suffix = target.suffix.lower()

    if suffix == ".deb":
        with target.open("rb") as stream:
            magic = stream.read(8)
        if magic == b"!<arch>\n":
            return Detection("deb", "high", "Debian binary package (ar archive)")
        return Detection("unknown", "low", "File has .deb extension but invalid archive magic")

    if suffix == ".jar":
        if zipfile.is_zipfile(target):
            return Detection("jar", "high", "Java archive (ZIP container)")
        return Detection("unknown", "low", "File has .jar extension but is not a valid ZIP archive")

    if suffix == ".appimage" or name.endswith(".appimage"):
        with target.open("rb") as stream:
            header = stream.read(12)
        if header.startswith(b"\x7fELF") and b"AI\x02" in header:
            return Detection("appimage", "high", "AppImage type 2 signature detected")
        if header.startswith(b"\x7fELF"):
            return Detection("appimage", "medium", "ELF file with AppImage extension; signature not confirmed")
        return Detection("unknown", "low", "File has AppImage extension but is not an ELF executable")

    if suffix in {".sh", ".bash"}:
        with target.open("rb") as stream:
            header = stream.read(128)
        if header.startswith(b"#!") or b"bash" in header[:64]:
            return Detection("shell-script", "high", "Shell script")
        return Detection("shell-script", "medium", "Script extension detected; shebang not confirmed")

    if suffix == ".rpm":
        with target.open("rb") as stream:
            magic = stream.read(4)
        if magic == b"\xed\xab\xee\xdb":
            return Detection("rpm", "high", "RPM package")
        return Detection("unknown", "low", "File has .rpm extension but invalid RPM signature")

    with target.open("rb") as stream:
        header = stream.read(4)
    if header == b"\x7fELF":
        return Detection("elf", "high", "Linux ELF executable or shared object")

    return Detection("unknown", "low", "No supported format signature or extension found")
