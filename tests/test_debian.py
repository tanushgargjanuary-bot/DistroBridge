from __future__ import annotations

import io
import sys
import tarfile
from pathlib import Path

import pytest

from distrobridge.compatibility import analyze_debian_package
from distrobridge.debian import inspect_deb, parse_dependencies


def _ar_member(name: str, data: bytes) -> bytes:
    header = (
        (name + "/").ljust(16)
        + "0".ljust(12)
        + "0".ljust(6)
        + "0".ljust(6)
        + "100644".ljust(8)
        + str(len(data)).ljust(10)
    ).encode("ascii") + bytes([96, 10])
    return header + data + (b"\n" if len(data) % 2 else b"")


def _deb(
    path: Path,
    control: str = "Package: demo-app\nVersion: 1.2-1\nArchitecture: amd64\n",
) -> Path:
    tar_buffer = io.BytesIO()
    with tarfile.open(fileobj=tar_buffer, mode="w:gz") as archive:
        payload = control.encode()
        info = tarfile.TarInfo("./control")
        info.size = len(payload)
        archive.addfile(info, io.BytesIO(payload))

    package = (
        b"!<arch>\n"
        + _ar_member("debian-binary", b"2.0\n")
        + _ar_member("control.tar.gz", tar_buffer.getvalue())
        + _ar_member("data.tar.gz", b"")
    )
    path.write_bytes(package)
    return path



def _control_tar(control: str) -> bytes:
    buffer = io.BytesIO()
    with tarfile.open(fileobj=buffer, mode="w:") as archive:
        payload = control.encode()
        info = tarfile.TarInfo("./control")
        info.size = len(payload)
        archive.addfile(info, io.BytesIO(payload))
    return buffer.getvalue()


def test_inspect_zstd_control_archive_with_bounded_external_decoder(tmp_path, monkeypatch):
    decoder_dir = tmp_path / "bin"
    decoder_dir.mkdir()
    decoder = decoder_dir / "zstd"
    decoder.write_text("#!/bin/sh\nexec /bin/cat\n")
    decoder.chmod(0o755)
    monkeypatch.setenv("PATH", str(decoder_dir))
    package = (
        b"!<arch>\n"
        + _ar_member("debian-binary", b"2.0\n")
        + _ar_member(
            "control.tar.zst",
            _control_tar("Package: zstd-demo\nVersion: 1.0-1\nArchitecture: amd64\n"),
        )
        + _ar_member("data.tar.gz", b"")
    )
    path = tmp_path / "zstd-demo.deb"
    path.write_bytes(package)
    inspected = inspect_deb(path)
    assert inspected.package == "zstd-demo"
    assert inspected.version == "1.0-1"


def test_zstd_control_archive_requires_decoder(tmp_path, monkeypatch):
    monkeypatch.setenv("PATH", "")
    package = (
        b"!<arch>\n"
        + _ar_member("debian-binary", b"2.0\n")
        + _ar_member("control.tar.zst", b"not-zstd")
        + _ar_member("data.tar.gz", b"")
    )
    path = tmp_path / "missing-zstd.deb"
    path.write_bytes(package)
    with pytest.raises(ValueError, match="optional zstd executable"):
        inspect_deb(path)


def test_zstd_control_archive_output_limit_is_enforced(tmp_path, monkeypatch):
    from distrobridge import debian

    decoder_dir = tmp_path / "bin"
    decoder_dir.mkdir()
    decoder = decoder_dir / "zstd"
    decoder.write_text("#!/bin/sh\nexec /usr/bin/head -c 4096 /dev/zero\n")
    decoder.chmod(0o755)
    monkeypatch.setenv("PATH", str(decoder_dir))
    monkeypatch.setattr(debian, "MAX_CONTROL_ARCHIVE", 128)
    with pytest.raises(ValueError, match="size limit"):
        debian._control_archive_bytes(".zst", b"input")


def test_parse_dependency_groups_and_alternatives():
    groups = parse_dependencies("libc6 (>= 2.34), libssl3 | libssl1.1, zlib1g:any")
    assert len(groups) == 3
    assert groups[0][0].operator == ">="
    assert groups[0][0].version == "2.34"
    assert [item.package for item in groups[1]] == ["libssl3", "libssl1.1"]
    assert groups[2][0].qualifier == "any"


def test_parse_dependency_architecture_and_profile():
    item = parse_dependencies("libfoo [amd64] <stage1>")[0][0]
    assert item.architectures == ("amd64",)
    assert item.profiles == ("stage1",)


@pytest.mark.parametrize("value", ["foo,", ",foo", "foo (>= 1", "foo || bar"])
def test_reject_malformed_dependency(value):
    with pytest.raises(ValueError):
        parse_dependencies(value)


def test_inspect_deb_reads_metadata_without_extracting(tmp_path: Path):
    package_path = _deb(
        tmp_path / "demo.deb",
        "Package: demo-app\nVersion: 1.2-1\nArchitecture: amd64\n"
        "Maintainer: Example <dev@example.invalid>\n"
        "Depends: libc6 (>= 2.34), libssl3 | libssl1.1\n"
        "Description: Demo app\n A second line\n",
    )
    package = inspect_deb(package_path)
    assert package.package == "demo-app"
    assert package.version == "1.2-1"
    assert package.architecture == "amd64"
    assert package.depends[0][0].package == "libc6"
    assert len(package.depends[1]) == 2
    assert "A second line" in package.description


def test_reject_invalid_deb_signature(tmp_path: Path):
    package = tmp_path / "bad.deb"
    package.write_bytes(b"not ar")
    with pytest.raises(ValueError):
        inspect_deb(package)


def test_reject_deb_without_payload_archive(tmp_path: Path):
    package = tmp_path / "incomplete.deb"
    package.write_bytes(b"!<arch>\n" + _ar_member("debian-binary", b"2.0\n"))
    with pytest.raises(ValueError, match="data.tar"):
        inspect_deb(package)


def test_reject_control_archive_without_required_metadata(tmp_path: Path):
    package = _deb(tmp_path / "missing-fields.deb", "Package: only-name\n")
    with pytest.raises(ValueError, match="Version"):
        inspect_deb(package)


def test_architecture_compatibility(tmp_path: Path):
    package = inspect_deb(_deb(tmp_path / "architecture.deb"))
    assert analyze_debian_package(package, "x86_64").architecture_compatible
    assert not analyze_debian_package(package, "aarch64").architecture_compatible


def test_container_mutations_require_approval():
    from distrobridge.containers import (
        ContainerEngine,
        create_environment,
        remove_environment,
    )

    engine = ContainerEngine("/usr/bin/podman", "podman", "5.0", True)
    with pytest.raises(PermissionError):
        create_environment(engine, "test")
    with pytest.raises(PermissionError):
        remove_environment(engine, "test")


def test_zstd_control_archive_timeout_kills_decoder(tmp_path, monkeypatch):
    from distrobridge import debian

    decoder_dir = tmp_path / "bin"
    decoder_dir.mkdir()
    decoder = decoder_dir / "zstd"
    decoder.write_text(f"#!{sys.executable}\nimport time\ntime.sleep(2)\n")
    decoder.chmod(0o755)
    monkeypatch.setenv("PATH", str(decoder_dir))
    monkeypatch.setattr(debian, "ZSTD_TIMEOUT_SECONDS", 0.02)
    with pytest.raises(ValueError, match="timed out"):
        debian._control_archive_bytes(".zst", b"input")
