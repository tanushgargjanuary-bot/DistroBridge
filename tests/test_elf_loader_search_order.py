from __future__ import annotations

import struct
import subprocess
from pathlib import Path

from distrobridge.inspection import inspect_elf


def _write_elf(path):
    header = bytearray(64)
    header[:4] = b"\x7fELF"
    header[4] = 2
    header[5] = 1
    struct.pack_into("<H", header, 16, 3)
    struct.pack_into("<H", header, 18, 62)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(header)


def _inspect_with_readelf(monkeypatch, app, outputs):
    import distrobridge.inspection as module

    monkeypatch.setattr(
        module.shutil,
        "which",
        lambda name: f"/usr/bin/{name}" if name in {"readelf", "ldconfig"} else None,
    )

    def runner(command, **kwargs):
        if command[0].endswith("ldconfig"):
            return subprocess.CompletedProcess(command, 0, "", "")
        target = command[-1]
        if command[1:4] == ["-h", "-l", "-d"]:
            output = outputs["root"]
        elif command[1] == "-d":
            output = outputs.get(target, "")
        elif command[1] in {"-n", "--version-info"}:
            output = ""
        else:
            raise AssertionError(command)
        return subprocess.CompletedProcess(command, 0, output, "")

    monkeypatch.setattr(module.subprocess, "run", runner)
    return inspect_elf(app)


def test_runpath_precedes_rpath_and_linker_cache(tmp_path, monkeypatch):
    app = tmp_path / "app"
    rpath_lib = tmp_path / "rpath" / "libdemo.so"
    runpath_lib = tmp_path / "runpath" / "libdemo.so"
    for path in (app, rpath_lib, runpath_lib):
        _write_elf(path)
    output = (
        " Type: DYN (Position-Independent Executable file)\n"
        " 0x0000000000000001 (NEEDED) Shared library: [libdemo.so]\n"
        f" 0x000000000000000f (RPATH) Library rpath: [{rpath_lib.parent}]\n"
        f" 0x000000000000001d (RUNPATH) Library runpath: [{runpath_lib.parent}]\n"
    )
    info = _inspect_with_readelf(monkeypatch, app, {"root": output})
    assert info.resolved == (("libdemo.so", str(runpath_lib)),)


def test_parent_rpath_is_inherited_for_transitive_dependencies(tmp_path, monkeypatch):
    app = tmp_path / "app"
    root_lib = tmp_path / "bundle" / "libroot.so"
    nested_lib = tmp_path / "bundle" / "libnested.so"
    for path in (app, root_lib, nested_lib):
        _write_elf(path)
    root_output = (
        " Type: DYN (Position-Independent Executable file)\n"
        " 0x0000000000000001 (NEEDED) Shared library: [libroot.so]\n"
        f" 0x000000000000000f (RPATH) Library rpath: [{root_lib.parent}]\n"
    )
    nested_output = (
        " 0x0000000000000001 (NEEDED) Shared library: [libnested.so]\n"
    )
    info = _inspect_with_readelf(
        monkeypatch,
        app,
        {"root": root_output, str(root_lib): nested_output},
    )
    assert ("libroot.so", str(root_lib)) in info.resolved
    assert any(
        parent == str(root_lib) and name == "libnested.so" and path == str(nested_lib)
        for parent, name, path in info.transitive_resolved
    )
    assert not info.transitive_missing


def test_parent_runpath_is_not_inherited_for_transitive_dependencies(tmp_path, monkeypatch):
    app = tmp_path / "app"
    root_lib = tmp_path / "runpath" / "libroot.so"
    nested_lib = tmp_path / "runpath" / "libnested.so"
    for path in (app, root_lib, nested_lib):
        _write_elf(path)
    root_output = (
        " Type: DYN (Position-Independent Executable file)\n"
        " 0x0000000000000001 (NEEDED) Shared library: [libroot.so]\n"
        f" 0x000000000000001d (RUNPATH) Library runpath: [{root_lib.parent}]\n"
    )
    nested_output = (
        " 0x0000000000000001 (NEEDED) Shared library: [libnested.so]\n"
    )
    info = _inspect_with_readelf(
        monkeypatch,
        app,
        {"root": root_output, str(root_lib): nested_output},
    )
    assert ("libroot.so", str(root_lib)) in info.resolved
    assert not info.transitive_resolved
    assert any("libnested.so" in item for item in info.transitive_missing)


def test_absolute_slash_needed_path_is_resolved_without_search_fallback(tmp_path, monkeypatch):
    app = tmp_path / "app"
    library = tmp_path / "bundle" / "libdemo.so"
    fallback = tmp_path / "fallback" / "libdemo.so"
    for path in (app, library, fallback):
        _write_elf(path)
    output = (
        " Type: DYN (Position-Independent Executable file)\n"
        f" 0x0000000000000001 (NEEDED) Shared library: [{library}]\n"
        f" 0x000000000000000f (RPATH) Library rpath: [{fallback.parent}]\n"
    )
    info = _inspect_with_readelf(monkeypatch, app, {"root": output})
    assert info.resolved == ((str(library), str(library)),)
    assert not info.missing


def test_relative_slash_needed_path_stays_unknown(tmp_path, monkeypatch):
    app = tmp_path / "app"
    library = tmp_path / "bundle" / "libdemo.so"
    _write_elf(app)
    _write_elf(library)
    output = (
        " Type: DYN (Position-Independent Executable file)\n"
        " 0x0000000000000001 (NEEDED) Shared library: [bundle/libdemo.so]\n"
    )
    info = _inspect_with_readelf(monkeypatch, app, {"root": output})
    assert not info.resolved
    assert not info.missing
    assert any("runtime working directory" in warning for warning in info.warnings)

    from distrobridge.dependency_resolution import analyze_elf_strategy

    report = analyze_elf_strategy(app, inspector=lambda _: info)
    assert report.strategy == "unknown"
    direct_check = next(check for check in report.checks if check.name == "direct_libraries")
    assert direct_check.status == "unknown"


def test_relative_slash_transitive_needed_path_stays_unknown(tmp_path, monkeypatch):
    app = tmp_path / "app"
    root_lib = tmp_path / "bundle" / "libroot.so"
    nested_lib = root_lib.parent / "nested" / "libnested.so"
    for path in (app, root_lib, nested_lib):
        _write_elf(path)
    root_output = (
        " Type: DYN (Position-Independent Executable file)\n"
        " 0x0000000000000001 (NEEDED) Shared library: [libroot.so]\n"
        f" 0x000000000000000f (RPATH) Library rpath: [{root_lib.parent}]\n"
    )
    nested_output = (
        " 0x0000000000000001 (NEEDED) Shared library: [nested/libnested.so]\n"
    )
    info = _inspect_with_readelf(
        monkeypatch,
        app,
        {"root": root_output, str(root_lib): nested_output},
    )
    assert not info.transitive_resolved
    assert not info.transitive_missing
    assert any("runtime working directory" in item for item in info.transitive_unknown)


def test_origin_token_in_direct_needed_path_resolves_from_executable_directory(tmp_path, monkeypatch):
    app = tmp_path / "bin" / "app"
    library = tmp_path / "bin" / "libdemo.so"
    _write_elf(app)
    _write_elf(library)
    output = (
        " Type: DYN (Position-Independent Executable file)\n"
        " 0x0000000000000001 (NEEDED) Shared library: [$ORIGIN/libdemo.so]\n"
    )
    info = _inspect_with_readelf(monkeypatch, app, {"root": output})
    assert info.resolved == (("$ORIGIN/libdemo.so", str(library)),)
    assert not info.missing


def test_braced_origin_token_in_transitive_needed_path_uses_library_directory(tmp_path, monkeypatch):
    app = tmp_path / "bin" / "app"
    root_lib = tmp_path / "bundle" / "libroot.so"
    nested_lib = tmp_path / "bundle" / "nested" / "libnested.so"
    for path in (app, root_lib, nested_lib):
        _write_elf(path)
    root_output = (
        " Type: DYN (Position-Independent Executable file)\n"
        f" 0x0000000000000001 (NEEDED) Shared library: [{root_lib}]\n"
    )
    nested_output = (
        " 0x0000000000000001 (NEEDED) Shared library: [${ORIGIN}/nested/libnested.so]\n"
    )
    info = _inspect_with_readelf(
        monkeypatch,
        app,
        {"root": root_output, str(root_lib): nested_output},
    )
    assert any(
        parent == str(root_lib)
        and name == "${ORIGIN}/nested/libnested.so"
        and path == str(nested_lib)
        for parent, name, path in info.transitive_resolved
    )
    assert not info.transitive_missing


def test_unresolved_dynamic_token_in_needed_path_stays_unknown(tmp_path, monkeypatch):
    app = tmp_path / "app"
    _write_elf(app)
    output = (
        " Type: DYN (Position-Independent Executable file)\n"
        " 0x0000000000000001 (NEEDED) Shared library: [$LIB/libdemo.so]\n"
    )
    info = _inspect_with_readelf(monkeypatch, app, {"root": output})
    assert not info.resolved
    assert not info.missing
    assert any("unresolved dynamic token" in warning for warning in info.warnings)


def test_origin_token_uses_absolute_directory_for_relative_executable_path(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    app = Path("bin/app")
    library = Path("bin/libdemo.so")
    _write_elf(app)
    _write_elf(library)
    output = (
        " Type: DYN (Position-Independent Executable file)\n"
        " 0x0000000000000001 (NEEDED) Shared library: [$ORIGIN/libdemo.so]\n"
    )
    info = _inspect_with_readelf(monkeypatch, app, {"root": output})
    assert info.resolved == (("$ORIGIN/libdemo.so", str(library.resolve())),)


def test_origin_runpath_is_absolute_for_relative_executable_path(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    app = Path("bin/app")
    library = Path("bin/lib/libdemo.so")
    _write_elf(app)
    _write_elf(library)
    output = (
        " Type: DYN (Position-Independent executable file)\\n"
        " 0x0000000000000001 (NEEDED) Shared library: [libdemo.so]\\n"
        " 0x000000000000001d (RUNPATH) Library runpath: [$ORIGIN/lib]\\n"
    )
    info = _inspect_with_readelf(monkeypatch, app, {"root": output})
    assert info.resolved == (("libdemo.so", str(library.resolve())),)
    assert not info.missing


def test_transitive_origin_rpath_is_absolute_for_relative_executable_path(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    app = Path("bin/app")
    root_lib = Path("bundle/libroot.so")
    nested_lib = Path("bundle/nested/libnested.so")
    for path in (app, root_lib, nested_lib):
        _write_elf(path)
    root_output = (
        " Type: DYN (Position-independent executable file)\\n"
        " 0x0000000000000001 (NEEDED) Shared library: [libroot.so]\\n"
        " 0x000000000000000f (RPATH) Library rpath: [$ORIGIN/../bundle]\\n"
    )
    nested_output = (
        " 0x0000000000000001 (NEEDED) Shared library: [libnested.so]\\n"
        " 0x000000000000000f (RPATH) Library rpath: [$ORIGIN/nested]\\n"
    )
    info = _inspect_with_readelf(
        monkeypatch,
        app,
        {"root": root_output, str(root_lib.resolve()): nested_output},
    )
    assert info.resolved == (("libroot.so", str(root_lib.resolve())),)
    assert any(
        parent == str(root_lib.resolve())
        and name == "libnested.so"
        and path == str(nested_lib.resolve())
        for parent, name, path in info.transitive_resolved
    )
    assert not info.transitive_missing
