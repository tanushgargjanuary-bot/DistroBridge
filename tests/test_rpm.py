from __future__ import annotations

import struct
from pathlib import Path

import pytest

from distrobridge.rpm import HEADER_MAGIC, RPM_MAGIC, inspect_rpm


def _header(entries: list[tuple[int, int, object]]) -> bytes:
    index = bytearray()
    store = bytearray()
    for tag, kind, value in entries:
        if kind == 6:
            position = len(store)
            store.extend(str(value).encode() + b"\0")
            count = 1
        elif kind == 8:
            position = len(store)
            values = list(value)
            for item in values:
                store.extend(str(item).encode() + b"\0")
            count = len(values)
        elif kind == 4:
            position = len(store)
            values = list(value) if isinstance(value, (list, tuple)) else [value]
            for item in values:
                store.extend(struct.pack(">I", item))
            count = len(values)
        else:
            raise AssertionError(kind)
        index.extend(struct.pack(">IIII", tag, kind, position, count))
    return HEADER_MAGIC + b"\0" * 4 + struct.pack(">II", len(entries), len(store)) + index + store


def _rpm(path: Path) -> Path:
    lead = (
        RPM_MAGIC + b"\x03\x00" + struct.pack(">HH", 0, 1)
        + b"demo".ljust(66, b"\0") + struct.pack(">HH", 1, 5) + b"\0" * 16
    )
    signature = _header([])
    tags = [
        (1000, 6, "demo"),
        (1001, 6, "2.4"),
        (1002, 6, "7.fc42"),
        (1003, 4, 1),
        (1004, 6, "Demo RPM package"),
        (1022, 6, "x86_64"),
        (1049, 8, ["libc.so.6", "libssl.so.3"]),
        (1050, 8, ["GLIBC_2.34", ""]),
        (1048, 4, [12, 0]),
        (1047, 8, ["demo", "demo-cli"]),
        (1113, 8, ["2.4", "2.4"]),
        (1112, 4, [8, 8]),
        (1054, 8, ["old-library"]),
        (1055, 8, ["1.0"]),
        (1053, 4, [8]),
        (1116, 4, [0, 1]),
        (1117, 8, ["demo", "demo.conf"]),
        (1118, 8, ["/usr/bin/", "/etc/demo/"]),
    ]
    main = _header(tags)
    path.write_bytes(lead + signature + main + b"payload-not-read")
    return path


def test_inspect_rpm_reads_metadata_without_reading_payload(tmp_path: Path):
    package = inspect_rpm(_rpm(tmp_path / "demo.rpm"))
    assert package.name == "demo"
    assert package.epoch == 1
    assert package.version == "2.4"
    assert package.release == "7.fc42"
    assert package.architecture == "x86_64"
    assert package.summary == "Demo RPM package"
    assert [item.name for item in package.requires] == ["libc.so.6", "libssl.so.3"]
    assert package.requires[0].version == "GLIBC_2.34"
    assert [item.name for item in package.provides] == ["demo", "demo-cli"]
    assert package.conflicts[0].name == "old-library"
    assert package.files == ("/usr/bin/demo", "/etc/demo/demo.conf")


def test_reject_invalid_rpm_signature(tmp_path: Path):
    path = tmp_path / "invalid.rpm"
    path.write_bytes(b"not rpm")
    with pytest.raises(ValueError, match="signature"):
        inspect_rpm(path)


def test_reject_truncated_rpm_header(tmp_path: Path):
    path = tmp_path / "truncated.rpm"
    path.write_bytes(RPM_MAGIC + b"\x03\x00" + b"\0" * 90)
    with pytest.raises(ValueError, match="header"):
        inspect_rpm(path)


def test_reject_oversized_rpm_header_index(tmp_path: Path):
    lead = (
        RPM_MAGIC + b"\x03\x00" + struct.pack(">HH", 0, 1)
        + b"demo".ljust(66, b"\0") + struct.pack(">HH", 1, 5) + b"\0" * 16
    )
    bad_header = HEADER_MAGIC + b"\0" * 4 + struct.pack(">II", 100001, 0)
    path = tmp_path / "oversized.rpm"
    path.write_bytes(lead + _header([]) + bad_header)
    with pytest.raises(ValueError, match="inspection limits"):
        inspect_rpm(path)


def test_reject_rpm_with_missing_required_tags(tmp_path: Path):
    lead = (
        RPM_MAGIC + b"\x03\x00" + struct.pack(">HH", 0, 1)
        + b"demo".ljust(66, b"\0") + struct.pack(">HH", 1, 5) + b"\0" * 16
    )
    path = tmp_path / "missing-tags.rpm"
    path.write_bytes(lead + _header([]) + _header([(1000, 6, "demo")]))
    with pytest.raises(ValueError, match="required tag"):
        inspect_rpm(path)


def test_rpm_architecture_analysis_is_conservative(tmp_path: Path):
    from distrobridge.compatibility import analyze_rpm_architecture

    package = inspect_rpm(_rpm(tmp_path / "compat.rpm"))
    assert analyze_rpm_architecture(package, "x86_64")["architecture_compatible"] is True
    assert analyze_rpm_architecture(package, "aarch64")["architecture_compatible"] is False


def test_rpm_backend_selection_is_fedora(tmp_path: Path):
    from distrobridge.backends import select_backend

    path = tmp_path / "sample.rpm"
    _rpm(path)
    assert select_backend(path).backend == "fedora-container"


def test_cli_inspects_rpm_metadata(tmp_path: Path, capsys):
    import json

    from distrobridge.cli import main

    path = _rpm(tmp_path / "cli.rpm")
    assert main(["inspect", str(path)]) == 0
    output = json.loads(capsys.readouterr().out)
    assert output["name"] == "demo"
    assert output["architecture"] == "x86_64"


def test_cli_exposes_fedora_commands():
    from distrobridge.cli import _parser

    args = _parser().parse_args(["fedora", "run", "--environment", "fedora-apps", "--command", "/usr/bin/demo"])
    assert args.command == "fedora"
    assert args.fedora_action == "run"
    assert args.environment == "fedora-apps"
