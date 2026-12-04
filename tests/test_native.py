from __future__ import annotations

import struct
import subprocess
import zipfile
from pathlib import Path

import pytest

from distrobridge.detection import detect_file
from distrobridge.engine import plan_execution
from distrobridge.inspection import inspect_elf, inspect_jar
from distrobridge.runtimes import parse_java_version


def test_java_version_legacy_and_modern():
    assert parse_java_version('java version "1.8.0_402"')[1] == 8
    assert parse_java_version('openjdk version "21.0.2"')[1] == 21


def test_inspect_jar_manifest(tmp_path: Path):
    jar = tmp_path / "app.jar"
    with zipfile.ZipFile(jar, "w") as archive:
        archive.writestr("META-INF/MANIFEST.MF", "Manifest-Version: 1.0\r\nMain-Class: demo.Main\r\nImplementation-Version: 2.0\r\n")
        archive.writestr("demo/Main.class", b"\xca\xfe\xba\xbe\x00\x00\x00\x3d")
    info = inspect_jar(jar)
    assert info.main_class == "demo.Main"
    assert info.implementation_version == "2.0"
    assert info.minimum_java_major == 17
    assert detect_file(jar).format == "jar"


def test_jar_without_manifest_entry_cannot_plan(tmp_path: Path, monkeypatch):
    jar = tmp_path / "library.jar"
    with zipfile.ZipFile(jar, "w") as archive:
        archive.writestr("data.txt", "x")
    monkeypatch.setattr("distrobridge.engine.discover_java", lambda *_: [])
    with pytest.raises(RuntimeError):
        plan_execution(jar)


def test_elf_header_architecture(tmp_path: Path, monkeypatch):
    binary = tmp_path / "binary"
    header = bytearray(64)
    header[:4] = b"\x7fELF"
    header[4] = 2
    header[5] = 1
    struct.pack_into("<H", header, 18, 62)
    binary.write_bytes(header)
    monkeypatch.setattr("distrobridge.inspection.shutil.which", lambda _: None)
    info = inspect_elf(binary)
    assert info.bits == 64
    assert info.machine == "x86_64"
    assert info.needed == ()
    assert not info.readelf_available


def test_invalid_elf_rejected(tmp_path: Path):
    binary = tmp_path / "bad"
    binary.write_bytes(b"nope")
    with pytest.raises(ValueError):
        inspect_elf(binary)


def test_appimage_signature(tmp_path: Path):
    app = tmp_path / "demo.AppImage"
    header = bytearray(64)
    header[:4] = b"\x7fELF"
    header[4] = 2
    header[5] = 1
    header[8:11] = b"AI\x02"
    app.write_bytes(header)
    assert detect_file(app).format == "appimage"


def test_shell_extension_does_not_require_shebang(tmp_path: Path):
    script = tmp_path / "install.sh"
    script.write_text("echo hi")
    assert detect_file(script).format == "shell-script"


def test_unconfirmed_appimage_is_not_executable(tmp_path: Path):
    app = tmp_path / "fake.AppImage"
    app.write_bytes(b"\x7fELF" + b"0" * 32)
    app.chmod(0o755)
    with pytest.raises(RuntimeError, match="signature is not confirmed"):
        plan_execution(app)


def test_execute_plan_uses_argument_vector(monkeypatch):
    from distrobridge.engine import ExecutionPlan, execute_plan
    captured = {}

    class Result:
        returncode = 7

    def fake_run(command, **kwargs):
        captured["command"] = command
        captured["kwargs"] = kwargs
        return Result()

    monkeypatch.setattr("distrobridge.engine.subprocess.run", fake_run)
    plan = ExecutionPlan("/tmp/program", "elf", "native", ("/tmp/program",))
    assert execute_plan(plan, ["two words", "--flag"]) == 7
    assert captured["command"] == ["/tmp/program", "two words", "--flag"]
    assert "shell" not in captured["kwargs"]


def test_inspect_elf_resolves_runpath_and_reports_library_path(tmp_path: Path, monkeypatch):
    binary = tmp_path / "program"
    header = bytearray(64)
    header[:4] = b"\x7fELF"
    header[4] = 2
    header[5] = 1
    struct.pack_into("<H", header, 18, 62)
    struct.pack_into("<H", header, 16, 3)
    binary.write_bytes(header)
    library_dir = tmp_path / "lib"
    library_dir.mkdir()
    library = library_dir / "libdemo.so"
    library_header = bytearray(64)
    library_header[:4] = b"\x7fELF"
    library_header[4] = 2
    library_header[5] = 1
    struct.pack_into("<H", library_header, 18, 62)
    library.write_bytes(library_header)

    output = (
        "  Type: DYN (Position-Independent Executable file)\n"
        "      [Requesting program interpreter: /lib64/ld-linux-x86-64.so.2]\n"
        " 0x0000000000000001 (NEEDED) Shared library: [libdemo.so]\n"
        " 0x000000000000001d (RUNPATH) Library runpath: [$ORIGIN/lib]\n"
    )

    def fake_which(name):
        return { "readelf": "/usr/bin/readelf", "ldconfig": None }.get(name)

    def fake_run(command, **kwargs):
        return subprocess.CompletedProcess(command, 0, output, "")

    monkeypatch.setattr("distrobridge.inspection.shutil.which", fake_which)
    monkeypatch.setattr("distrobridge.inspection.subprocess.run", fake_run)
    info = inspect_elf(binary)
    assert info.runpath == ("$ORIGIN/lib",)
    assert info.resolved == (("libdemo.so", str(library)),)
    assert info.missing == ()


def test_inspect_elf_rejects_wrong_class_library_from_runpath(tmp_path: Path, monkeypatch):
    binary = tmp_path / "program"
    header = bytearray(64)
    header[:4] = b"\x7fELF"
    header[4] = 2
    header[5] = 1
    struct.pack_into("<H", header, 18, 62)
    struct.pack_into("<H", header, 16, 3)
    binary.write_bytes(header)
    library_dir = tmp_path / "lib"
    library_dir.mkdir()
    library = library_dir / "libdemo.so"
    wrong_library = bytearray(64)
    wrong_library[:4] = b"\x7fELF"
    wrong_library[4] = 1
    wrong_library[5] = 1
    struct.pack_into("<H", wrong_library, 18, 3)
    library.write_bytes(wrong_library)

    output = (
        "  Type: DYN (Position-Independent Executable file)\n"
        " 0x0000000000000001 (NEEDED) Shared library: [libdemo.so]\n"
        " 0x000000000000001d (RUNPATH) Library runpath: [$ORIGIN/lib]\n"
    )

    def fake_which(name):
        return "/usr/bin/readelf" if name == "readelf" else None

    def fake_run(command, **kwargs):
        return subprocess.CompletedProcess(command, 0, output, "")

    monkeypatch.setattr("distrobridge.inspection.shutil.which", fake_which)
    monkeypatch.setattr("distrobridge.inspection.subprocess.run", fake_run)
    info = inspect_elf(binary)
    assert info.missing == ("libdemo.so",)
    assert info.incompatible == (("libdemo.so", str(library)),)



def test_jar_inspection_rejects_path_traversal(tmp_path):
    jar = tmp_path / "unsafe.jar"
    with zipfile.ZipFile(jar, "w") as archive:
        archive.writestr("../escape.class", b"not a class")
    with pytest.raises(ValueError, match="unsafe member path"):
        inspect_jar(jar)


def test_jar_inspection_rejects_oversized_manifest(tmp_path):
    jar = tmp_path / "large-manifest.jar"
    with zipfile.ZipFile(jar, "w") as archive:
        archive.writestr("META-INF/MANIFEST.MF", "X: " + ("a" * (1024 * 1024)))
    with pytest.raises(ValueError, match="1 MiB"):
        inspect_jar(jar)
