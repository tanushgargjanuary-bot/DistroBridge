from pathlib import Path

import pytest

from distrobridge.detection import detect_file


def test_detect_deb(tmp_path: Path) -> None:
    package = tmp_path / "sample.deb"
    package.write_bytes(b"!<arch>\n" + b"0" * 32)
    assert detect_file(package).format == "deb"


def test_reject_invalid_deb(tmp_path: Path) -> None:
    package = tmp_path / "broken.deb"
    package.write_bytes(b"not a package")
    assert detect_file(package).format == "unknown"


def test_detect_jar(tmp_path: Path) -> None:
    import zipfile

    package = tmp_path / "sample.jar"
    with zipfile.ZipFile(package, "w") as archive:
        archive.writestr("META-INF/MANIFEST.MF", "Manifest-Version: 1.0")
    assert detect_file(package).format == "jar"


def test_detect_elf(tmp_path: Path) -> None:
    binary = tmp_path / "program"
    binary.write_bytes(b"\x7fELF" + b"0" * 32)
    assert detect_file(binary).format == "elf"


def test_missing_file() -> None:
    with pytest.raises(FileNotFoundError):
        detect_file("/definitely/not/a/real/distrobridge-file")


def test_directory_rejected(tmp_path: Path) -> None:
    with pytest.raises(IsADirectoryError):
        detect_file(tmp_path)


def test_detect_rpm(tmp_path: Path) -> None:
    package = tmp_path / "sample.rpm"
    package.write_bytes(b"\\xed\\xab\\xee\\xdb" + b"0" * 60)
    assert detect_file(package).format == "rpm"


def test_reject_invalid_rpm_signature(tmp_path: Path) -> None:
    package = tmp_path / "broken.rpm"
    package.write_bytes(b"not an RPM")
    assert detect_file(package).format == "unknown"
