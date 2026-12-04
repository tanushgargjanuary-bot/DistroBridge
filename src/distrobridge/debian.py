"""Read-only Debian .deb inspection and dependency-expression parsing."""
from __future__ import annotations

import bz2
import gzip
import io
import lzma
import os
import re
import selectors
import shutil
import subprocess
import tarfile
import tempfile
import time
from dataclasses import asdict, dataclass
from pathlib import Path

AR_MAGIC = b"!<arch>\n"
MAX_CONTROL_ARCHIVE = 32 * 1024 * 1024
MAX_CONTROL_FILE = 1024 * 1024
MAX_CONTROL_MEMBERS = 10000
ZSTD_TIMEOUT_SECONDS = 10
ZSTD_CHUNK_SIZE = 65536


@dataclass(frozen=True)
class Dependency:
    package: str
    qualifier: str | None = None
    operator: str | None = None
    version: str | None = None
    architectures: tuple[str, ...] = ()
    profiles: tuple[str, ...] = ()


@dataclass(frozen=True)
class DebianPackage:
    package: str
    version: str
    architecture: str
    maintainer: str | None
    description: str | None
    depends: tuple[tuple[Dependency, ...], ...]
    pre_depends: tuple[tuple[Dependency, ...], ...]
    recommends: tuple[tuple[Dependency, ...], ...]
    conflicts: tuple[tuple[Dependency, ...], ...]
    breaks: tuple[tuple[Dependency, ...], ...]
    provides: tuple[tuple[Dependency, ...], ...]


def _split_top_level(value: str, separator: str) -> list[str]:
    parts: list[str] = []
    start = 0
    round_depth = square_depth = angle_depth = 0

    for index, char in enumerate(value):
        if char == "(":
            round_depth += 1
        elif char == ")":
            round_depth -= 1
        elif char == "[":
            square_depth += 1
        elif char == "]":
            square_depth -= 1
        elif char == "<" and round_depth == 0:
            angle_depth += 1
        elif char == ">" and round_depth == 0:
            angle_depth -= 1
        elif char == separator and not (round_depth or square_depth or angle_depth):
            parts.append(value[start:index].strip())
            start = index + 1

        if min(round_depth, square_depth, angle_depth) < 0:
            raise ValueError("Malformed Debian dependency expression")

    if round_depth or square_depth or angle_depth:
        raise ValueError("Unbalanced Debian dependency expression")

    parts.append(value[start:].strip())
    if any(not part for part in parts):
        raise ValueError("Empty item in Debian dependency expression")
    return parts


_DEPENDENCY_RE = re.compile(
    r"^(?P<package>[a-z0-9][a-z0-9+.-]*)"
    r"(?::(?P<qualifier>[a-z0-9-]+))?"
    r"(?:\s*\(\s*(?P<operator><<|<=|=|>=|>>)\s*(?P<version>[^)]+)\))?"
    r"(?:\s*\[(?P<architectures>[^\]]+)\])?"
    r"(?:\s*<(?P<profiles>[^>]+)>)?$"
)


def parse_dependencies(value: str | None) -> tuple[tuple[Dependency, ...], ...]:
    """Parse comma-separated dependency groups and pipe-separated alternatives."""
    if not value or not value.strip():
        return ()

    groups: list[tuple[Dependency, ...]] = []
    for group in _split_top_level(value, ","):
        alternatives: list[Dependency] = []
        for item in _split_top_level(group, "|"):
            match = _DEPENDENCY_RE.fullmatch(item)
            if not match:
                raise ValueError(f"Unsupported or malformed Debian dependency: {item!r}")

            data = match.groupdict()
            alternatives.append(
                Dependency(
                    package=data["package"],
                    qualifier=data["qualifier"],
                    operator=data["operator"],
                    version=data["version"].strip() if data["version"] else None,
                    architectures=(
                        tuple(data["architectures"].split()) if data["architectures"] else ()
                    ),
                    profiles=tuple(data["profiles"].split()) if data["profiles"] else (),
                )
            )
        groups.append(tuple(alternatives))

    return tuple(groups)


def parse_control(text: str) -> dict[str, str]:
    fields: dict[str, str] = {}
    current: str | None = None

    for line in text.replace("\r\n", "\n").split("\n"):
        if not line:
            continue
        if line[0].isspace():
            if current is None:
                raise ValueError("Control file starts with a continuation line")
            fields[current] += "\n" + line[1:]
            continue
        if ":" not in line:
            raise ValueError(f"Malformed Debian control field: {line!r}")

        key, value = line.split(":", 1)
        key = key.strip()
        if not key or key in fields:
            raise ValueError(f"Empty or duplicate Debian control field: {key!r}")
        current = key
        fields[key] = value.lstrip()

    return fields


def _read_ar_members(path: Path) -> dict[str, bytes]:
    """Read metadata members; skip the potentially huge data.tar payload."""
    members: dict[str, bytes] = {}
    file_size = path.stat().st_size

    with path.open("rb") as stream:
        if stream.read(8) != AR_MAGIC:
            raise ValueError("Invalid Debian package: missing ar archive signature")

        while True:
            header = stream.read(60)
            if not header:
                break
            if len(header) != 60 or header[58:60] != b"\x60\n":
                raise ValueError("Malformed ar member header in Debian package")

            raw_name = header[:16].decode("ascii", "strict").strip()
            size_text = header[48:58].decode("ascii", "strict").strip()
            if not size_text.isdigit():
                raise ValueError("Invalid ar member size")

            size = int(size_text)
            if raw_name.startswith(("/", "#1/")) or raw_name in {"/", "//"}:
                raise ValueError("Unsupported extended ar member naming in Debian package")

            name = raw_name.removesuffix("/")
            if name in members:
                raise ValueError(f"Duplicate ar member: {name}")
            if stream.tell() + size + (size % 2) > file_size:
                raise ValueError("Truncated ar member in Debian package")
            if name.startswith("control.tar") and size > MAX_CONTROL_ARCHIVE:
                raise ValueError("Debian control archive exceeds the inspection size limit")
            if name == "debian-binary" and size > 32:
                raise ValueError("Invalid debian-binary member size")

            if name.startswith("control.tar") or name == "debian-binary":
                members[name] = stream.read(size)
                if len(members[name]) != size:
                    raise ValueError("Truncated Debian archive member")
            elif name.startswith("data.tar"):
                members[name] = b""
                stream.seek(size, io.SEEK_CUR)
            else:
                stream.seek(size, io.SEEK_CUR)

            if size % 2 and stream.read(1) != b"\n":
                raise ValueError("Invalid ar archive padding")

    return members


def _decompress_zstd(data: bytes) -> bytes:
    """Decompress zstd metadata with strict time and expanded-size bounds."""
    executable = shutil.which("zstd")
    if not executable:
        raise ValueError("zstd control archive requires the optional zstd executable")
    with tempfile.TemporaryFile() as source:
        source.write(data)
        source.seek(0)
        try:
            process = subprocess.Popen(
                [executable, "-q", "-d", "-c"], stdin=source,
                stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
            )
        except OSError as exc:
            raise ValueError(f"Cannot start zstd decompressor: {exc}") from exc
        assert process.stdout is not None
        output = bytearray()
        deadline = time.monotonic() + ZSTD_TIMEOUT_SECONDS
        selector = selectors.DefaultSelector()
        selector.register(process.stdout, selectors.EVENT_READ)
        try:
            while True:
                remaining = deadline - time.monotonic()
                if remaining <= 0 or not selector.select(remaining):
                    raise ValueError("zstd control archive decompression timed out")
                chunk = os.read(process.stdout.fileno(), ZSTD_CHUNK_SIZE)
                if not chunk:
                    break
                output.extend(chunk)
                if len(output) > MAX_CONTROL_ARCHIVE:
                    raise ValueError("Expanded Debian control archive exceeds the inspection size limit")
            try:
                code = process.wait(timeout=max(0.0, deadline - time.monotonic()))
            except subprocess.TimeoutExpired as exc:
                raise ValueError("zstd control archive decompression timed out") from exc
            if code != 0:
                raise ValueError("Cannot decompress Debian zstd control archive")
            return bytes(output)
        finally:
            selector.close()
            if process.poll() is None:
                process.kill()
                process.wait()
            process.stdout.close()


def _control_archive_bytes(name: str, data: bytes) -> bytes:
    try:
        source = io.BytesIO(data)
        if name.endswith(".gz"):
            reader = gzip.GzipFile(fileobj=source)
            with reader:
                expanded = reader.read(MAX_CONTROL_ARCHIVE + 1)
        elif name.endswith(".bz2"):
            reader = bz2.BZ2File(source)
            with reader:
                expanded = reader.read(MAX_CONTROL_ARCHIVE + 1)
        elif name.endswith(".xz"):
            reader = lzma.LZMADecompressor(memlimit=128 * 1024 * 1024)
            expanded = reader.decompress(data, max_length=MAX_CONTROL_ARCHIVE + 1)
            if not reader.eof and len(expanded) <= MAX_CONTROL_ARCHIVE:
                raise ValueError("Truncated or over-limit xz control archive")
        elif name.endswith(".zst"):
            expanded = _decompress_zstd(data)
        else:
            raise ValueError(f"Unsupported Debian control archive compression: {name}")
    except (OSError, EOFError, lzma.LZMAError) as exc:
        raise ValueError(f"Cannot decompress Debian control archive {name}: {exc}") from exc

    if len(expanded) > MAX_CONTROL_ARCHIVE:
        raise ValueError("Expanded Debian control archive exceeds the inspection size limit")
    return expanded


def inspect_deb(path: str | Path) -> DebianPackage:
    """Read only the package control archive. Payload files are never extracted."""
    target = Path(path).expanduser()
    if not target.is_file():
        raise FileNotFoundError(target)

    members = _read_ar_members(target)
    if members.get("debian-binary") != b"2.0\n":
        raise ValueError("Unsupported or invalid Debian package format (expected debian-binary 2.0)")

    data_archives = [name for name in members if name.startswith("data.tar")]
    if len(data_archives) != 1:
        raise ValueError("Debian package must contain exactly one data.tar payload archive")

    control_names = [name for name in members if name.startswith("control.tar")]
    if len(control_names) != 1:
        raise ValueError("Debian package must contain exactly one control.tar archive")

    unpacked = _control_archive_bytes(control_names[0], members[control_names[0]])
    try:
        with tarfile.open(fileobj=io.BytesIO(unpacked), mode="r:") as archive:
            control_member = None
            for index, item in enumerate(archive):
                if index >= MAX_CONTROL_MEMBERS:
                    raise ValueError("Debian control archive contains too many members")
                if item.name in {"control", "./control"}:
                    control_member = item
                    break

            if control_member is None or not control_member.isfile():
                raise ValueError("Debian control archive does not contain a regular control file")
            if control_member.size > MAX_CONTROL_FILE:
                raise ValueError("Debian control file exceeds the inspection size limit")

            source = archive.extractfile(control_member)
            if source is None:
                raise ValueError("Cannot read Debian control file")
            raw = source.read(MAX_CONTROL_FILE + 1)
    except (tarfile.TarError, OSError) as exc:
        raise ValueError(f"Invalid Debian control tar archive: {exc}") from exc

    if len(raw) > MAX_CONTROL_FILE:
        raise ValueError("Debian control file exceeds the inspection size limit")

    fields = parse_control(raw.decode("utf-8", "replace"))
    required = ("Package", "Version", "Architecture")
    missing = [key for key in required if not fields.get(key)]
    if missing:
        raise ValueError("Debian control metadata missing required field(s): " + ", ".join(missing))

    return DebianPackage(
        package=fields["Package"],
        version=fields["Version"],
        architecture=fields["Architecture"],
        maintainer=fields.get("Maintainer"),
        description=fields.get("Description"),
        depends=parse_dependencies(fields.get("Depends")),
        pre_depends=parse_dependencies(fields.get("Pre-Depends")),
        recommends=parse_dependencies(fields.get("Recommends")),
        conflicts=parse_dependencies(fields.get("Conflicts")),
        breaks=parse_dependencies(fields.get("Breaks")),
        provides=parse_dependencies(fields.get("Provides")),
    )


def package_dict(package: DebianPackage) -> dict[str, object]:
    return asdict(package)
