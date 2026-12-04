"""Bounded, read-only RPM header inspection. Package payloads are never extracted."""
from __future__ import annotations

import struct
from dataclasses import asdict, dataclass
from pathlib import Path, PurePosixPath
from typing import BinaryIO

RPM_MAGIC = b"\xed\xab\xee\xdb"
HEADER_MAGIC = b"\x8e\xad\xe8\x01"
LEAD_SIZE = 96
MAX_HEADER_INDEXES = 100_000
MAX_HEADER_STORE = 32 * 1024 * 1024
MAX_HEADER_SIZE = MAX_HEADER_INDEXES * 16 + MAX_HEADER_STORE
MAX_STRING = 1024 * 1024

# RPM tag IDs from the RPM file format.
TAG_NAME = 1000
TAG_VERSION = 1001
TAG_RELEASE = 1002
TAG_EPOCH = 1003
TAG_SUMMARY = 1004
TAG_ARCH = 1022
TAG_PROVIDENAME = 1047
TAG_REQUIREFLAGS = 1048
TAG_REQUIRENAME = 1049
TAG_REQUIREVERSION = 1050
TAG_CONFLICTFLAGS = 1053
TAG_CONFLICTNAME = 1054
TAG_CONFLICTVERSION = 1055
TAG_PROVIDEFLAGS = 1112
TAG_PROVIDEVERSION = 1113
TAG_DIRINDEXES = 1116
TAG_BASENAMES = 1117
TAG_DIRNAMES = 1118


@dataclass(frozen=True)
class RpmDependency:
    name: str
    version: str | None = None
    flags: int = 0


@dataclass(frozen=True)
class RpmPackage:
    name: str
    epoch: int
    version: str
    release: str
    architecture: str
    summary: str | None
    requires: tuple[RpmDependency, ...]
    provides: tuple[RpmDependency, ...]
    conflicts: tuple[RpmDependency, ...]
    files: tuple[str, ...]


def _read_exact(stream: BinaryIO, size: int, label: str) -> bytes:
    data = stream.read(size)
    if len(data) != size:
        raise ValueError(f"Truncated RPM {label}")
    return data


def _read_header(stream: BinaryIO) -> dict[int, tuple[int, list[object]]]:
    start = stream.tell()
    fixed = _read_exact(stream, 16, "header")
    if fixed[:4] != HEADER_MAGIC or fixed[4:8] != b"\0\0\0\0":
        raise ValueError("Invalid RPM header magic or reserved bytes")
    index_count, store_size = struct.unpack(">II", fixed[8:16])
    if index_count > MAX_HEADER_INDEXES or store_size > MAX_HEADER_STORE:
        raise ValueError("RPM header exceeds inspection limits")
    index_bytes = _read_exact(stream, index_count * 16, "header index")
    store = _read_exact(stream, store_size, "header store")
    if stream.tell() - start > MAX_HEADER_SIZE:
        raise ValueError("RPM header exceeds inspection limits")

    result: dict[int, tuple[int, list[object]]] = {}
    for offset in range(0, len(index_bytes), 16):
        tag, kind, position, count = struct.unpack(">IIII", index_bytes[offset:offset + 16])
        if tag in result:
            raise ValueError(f"Duplicate RPM header tag: {tag}")
        if position > len(store) or count > MAX_HEADER_INDEXES:
            raise ValueError(f"Invalid RPM header entry bounds for tag {tag}")
        values: list[object]
        if kind == 0:
            if count != 0:
                raise ValueError(f"Invalid RPM null tag count for tag {tag}")
            values = []
        elif kind in (1, 2, 3, 4, 5):
            widths = {1: 1, 2: 1, 3: 2, 4: 4, 5: 8}
            width = widths[kind]
            end = position + count * width
            if end > len(store):
                raise ValueError(f"RPM integer tag {tag} exceeds header store")
            fmt = {1: "B", 2: "B", 3: "H", 4: "I", 5: "Q"}[kind]
            values = list(struct.unpack(f">{count}{fmt}", store[position:end])) if count else []
        elif kind in (6, 8, 9):
            if kind == 6:
                if count != 1:
                    raise ValueError(f"Invalid RPM scalar string count for tag {tag}")
                end = store.find(b"\0", position)
                if end < 0 or end - position > MAX_STRING:
                    raise ValueError(f"Invalid RPM string tag {tag}")
                values = [store[position:end].decode("utf-8", "replace")]
            else:
                values = []
                cursor = position
                for _ in range(count):
                    end = store.find(b"\0", cursor)
                    if end < 0 or end - cursor > MAX_STRING:
                        raise ValueError(f"Invalid RPM string-array tag {tag}")
                    values.append(store[cursor:end].decode("utf-8", "replace"))
                    cursor = end + 1
        elif kind == 7:
            end = position + count
            if end > len(store):
                raise ValueError(f"RPM binary tag {tag} exceeds header store")
            values = [store[position:end]]
        else:
            raise ValueError(f"Unsupported RPM header data type {kind} for tag {tag}")
        result[tag] = (kind, values)
    return result


def _first(header: dict[int, tuple[int, list[object]]], tag: int, required: bool = False):
    entry = header.get(tag)
    if not entry or not entry[1]:
        if required:
            raise ValueError(f"RPM package header is missing required tag {tag}")
        return None
    return entry[1][0]


def _dependencies(
    header: dict[int, tuple[int, list[object]]],
    names_tag: int,
    versions_tag: int,
    flags_tag: int,
) -> tuple[RpmDependency, ...]:
    names = header.get(names_tag, (0, []))[1]
    versions = header.get(versions_tag, (0, []))[1]
    flags = header.get(flags_tag, (0, []))[1]
    if len(versions) not in (0, len(names)) or len(flags) not in (0, len(names)):
        raise ValueError(f"Inconsistent RPM dependency arrays for tag {names_tag}")
    return tuple(
        RpmDependency(
            str(name),
            str(versions[index]) if versions else None,
            int(flags[index]) if flags else 0,
        )
        for index, name in enumerate(names)
    )


def _file_paths(header: dict[int, tuple[int, list[object]]]) -> tuple[str, ...]:
    basenames = header.get(TAG_BASENAMES, (0, []))[1]
    dirnames = header.get(TAG_DIRNAMES, (0, []))[1]
    indexes = header.get(TAG_DIRINDEXES, (0, []))[1]
    if not (len(basenames) == len(indexes) or not basenames and not indexes):
        raise ValueError("Inconsistent RPM file-list metadata arrays")
    if bool(basenames) != bool(dirnames):
        raise ValueError("Incomplete RPM file-list metadata")
    paths = []
    for basename, index in zip(basenames, indexes):
        if not isinstance(index, int) or index < 0 or index >= len(dirnames):
            raise ValueError("Invalid RPM file-list directory index")
        directory = str(dirnames[index])
        name = str(basename)
        if (
            not directory.startswith("/")
            or ".." in PurePosixPath(directory).parts
            or not name
            or "/" in name
            or name in {".", ".."}
        ):
            raise ValueError("Unsafe path in RPM file-list metadata")
        paths.append(directory.rstrip("/") + "/" + name)
    return tuple(paths)


def inspect_rpm(path: str | Path) -> RpmPackage:
    """Inspect RPM lead and metadata headers without running scripts or reading payload."""
    target = Path(path).expanduser()
    if not target.is_file():
        raise FileNotFoundError(target)
    with target.open("rb") as stream:
        magic = _read_exact(stream, 4, "lead signature")
        if magic != RPM_MAGIC:
            raise ValueError("Invalid RPM lead signature")
        lead = magic + _read_exact(stream, LEAD_SIZE - 4, "lead")
        if lead[4:6] != b"\x03\x00":
            raise ValueError("Unsupported RPM lead version")
        _read_header(stream)
        padding = (-stream.tell()) % 8
        if padding:
            _read_exact(stream, padding, "signature-header padding")
        header = _read_header(stream)

    epoch = _first(header, TAG_EPOCH)
    summary = _first(header, TAG_SUMMARY)
    return RpmPackage(
        name=str(_first(header, TAG_NAME, required=True)),
        epoch=int(epoch or 0),
        version=str(_first(header, TAG_VERSION, required=True)),
        release=str(_first(header, TAG_RELEASE, required=True)),
        architecture=str(_first(header, TAG_ARCH, required=True)),
        summary=str(summary) if summary is not None else None,
        requires=_dependencies(header, TAG_REQUIRENAME, TAG_REQUIREVERSION, TAG_REQUIREFLAGS),
        provides=_dependencies(header, TAG_PROVIDENAME, TAG_PROVIDEVERSION, TAG_PROVIDEFLAGS),
        conflicts=_dependencies(header, TAG_CONFLICTNAME, TAG_CONFLICTVERSION, TAG_CONFLICTFLAGS),
        files=_file_paths(header),
    )


def package_dict(package: RpmPackage) -> dict[str, object]:
    return asdict(package)
