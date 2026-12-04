from __future__ import annotations

import shutil
from pathlib import Path

import pytest

from distrobridge.dependency_resolution import analyze_elf_strategy
from distrobridge.inspection import (
    ElfInfo,
    inspect_elf,
    parse_elf_version_definitions,
    parse_elf_version_requirements,
)


def test_parse_elf_version_requirements_by_shared_library():
    output = """\
Version symbols section '.gnu.version' contains 3 entries:
Version needs section '.gnu.version_r' contains 2 entries:
  000000: Version: 1  File: libc.so.6  Cnt: 2
  0x0010:   Name: GLIBC_2.34  Flags: none  Version: 3
  0x0020:   Name: GLIBC_2.2.5  Flags: none  Version: 2
  0x0030: Version: 1  File: libssl.so.3  Cnt: 1
  0x0040:   Name: OPENSSL_3.0.0  Flags: none  Version: 4
Version symbols section '.gnu.version' contains 1 entries:
"""
    assert parse_elf_version_requirements(output) == {
        "libc.so.6": ("GLIBC_2.2.5", "GLIBC_2.34"),
        "libssl.so.3": ("OPENSSL_3.0.0",),
    }


def test_parse_elf_version_definitions():
    output = """\
Version definition section '.gnu.version_d' contains 2 entries:
  000000: Rev: 1  Flags: BASE  Index: 1  Cnt: 1  Name: libc.so.6
  0x001c: Rev: 1  Flags: none  Index: 2  Cnt: 1  Name: GLIBC_2.34
Version needs section '.gnu.version_r' contains 0 entries:
"""
    assert parse_elf_version_definitions(output) == {"libc.so.6", "GLIBC_2.34"}


def _elf(**overrides):
    values = {
        "bits": 64,
        "endian": "little",
        "machine": "x86_64",
        "interpreter": None,
        "needed": ("libc.so.6",),
        "static": False,
        "readelf_available": True,
        "elf_type": "ET_DYN",
        "resolved": (("libc.so.6", "/usr/lib/libc.so.6"),),
    }
    values.update(overrides)
    return ElfInfo(**values)


def test_missing_required_symbol_version_recommends_compatible_userspace():
    report = analyze_elf_strategy(
        "/tmp/example",
        host_architecture="x86_64",
        inspector=lambda _: _elf(version_missing=(("libc.so.6", "GLIBC_2.39"),)),
    )
    assert report.strategy == "container"
    assert report.missing == ("libc.so.6 requires GLIBC_2.39",)


def test_incomplete_symbol_version_evidence_never_claims_native():
    report = analyze_elf_strategy(
        "/tmp/example",
        host_architecture="x86_64",
        inspector=lambda _: _elf(version_unknown=("libc.so.6",), version_checked=False),
    )
    assert report.strategy == "unknown"
    assert report.unknown == ("libc.so.6",)


def test_missing_library_takes_precedence_over_unknown_version_evidence():
    report = analyze_elf_strategy(
        "/tmp/example",
        host_architecture="x86_64",
        inspector=lambda _: _elf(
            missing=("libmissing.so",),
            version_unknown=("libc.so.6",),
            version_checked=False,
        ),
    )
    assert report.strategy == "container"
    assert report.missing == ("libmissing.so",)


def test_matching_symbol_version_evidence_can_retain_native_strategy():
    report = analyze_elf_strategy(
        "/tmp/example",
        host_architecture="x86_64",
        inspector=lambda _: _elf(version_checked=True),
    )
    assert report.strategy == "native"



@pytest.mark.skipif(
    shutil.which("readelf") is None or not Path("/bin/ls").exists(),
    reason="requires Linux readelf and /bin/ls",
)
def test_inspect_elf_checks_symbol_versions_for_host_binary():
    info = inspect_elf("/bin/ls")
    assert info.version_checked
    assert not info.version_missing
    assert not info.version_unknown


def test_weak_symbol_version_requirements_are_not_hard_failures():
    output = """\
Version needs section '.gnu.version_r' contains 1 entries:
  000000: Version: 1  File: liboptional.so.1  Cnt: 1
  0x0010:   Name: OPTIONAL_1.0  Flags: WEAK  Version: 2
Version symbols section '.gnu.version' contains 1 entries:
"""
    assert parse_elf_version_requirements(output) == {"liboptional.so.1": ()}


def test_parse_x86_isa_requirement():
    from distrobridge.inspection import parse_x86_isa_requirement
    assert parse_x86_isa_requirement("Properties: x86 ISA needed: x86-64-v3") == "x86-64-v3"
    assert parse_x86_isa_requirement("Properties: x86 ISA needed: x86-64-v4") == "x86-64-v4"
    assert parse_x86_isa_requirement("GNU_PROPERTY_X86_FEATURE_1_AND") is None


def test_x86_isa_requirement_blocks_unsupported_host_even_in_container():
    from distrobridge.dependency_resolution import X86_64_ISA_FLAGS
    required = X86_64_ISA_FLAGS["x86-64-v3"]
    report = analyze_elf_strategy(
        "/tmp/example", host_architecture="x86_64",
        inspector=lambda _: _elf(isa_level="x86-64-v3"),
        cpu_flags=required - {"avx2"},
    )
    assert report.strategy == "blocked"
    assert report.missing == ("x86-64-v3",)
    assert "Containers share the host CPU" in report.limitations[0]


def test_x86_isa_requirement_passes_with_required_host_flags():
    from distrobridge.dependency_resolution import X86_64_ISA_FLAGS
    report = analyze_elf_strategy(
        "/tmp/example", host_architecture="x86_64",
        inspector=lambda _: _elf(isa_level="x86-64-v2"),
        cpu_flags=set(X86_64_ISA_FLAGS["x86-64-v2"]),
    )
    assert report.strategy == "native"


def test_cpu_flags_reader(tmp_path):
    from distrobridge.dependency_resolution import read_host_cpu_flags
    cpuinfo = tmp_path / "cpuinfo"
    cpuinfo.write_text("processor : 0\nflags : sse4_2 avx avx2\n")
    assert read_host_cpu_flags(cpuinfo) == {"sse4_2", "avx", "avx2"}
    assert read_host_cpu_flags(tmp_path / "missing") is None


def test_cpu_flags_reader_uses_intersection_for_heterogeneous_hosts(tmp_path):
    from distrobridge.dependency_resolution import read_host_cpu_flags
    cpuinfo = tmp_path / "cpuinfo"
    cpuinfo.write_text(
        "processor : 0\nflags : sse4_2 avx avx2\n"
        "processor : 1\nflags : sse4_2 avx\n"
    )
    assert read_host_cpu_flags(cpuinfo) == {"sse4_2", "avx"}



def _write_test_elf(path):
    import struct
    header = bytearray(64)
    header[:4] = b"\x7fELF"
    header[4] = 2
    header[5] = 1
    struct.pack_into("<H", header, 16, 3)
    struct.pack_into("<H", header, 18, 62)
    path.write_bytes(header)


def test_inspect_elf_walks_transitive_dependencies(tmp_path, monkeypatch):
    import subprocess

    import distrobridge.inspection as module

    app = tmp_path / "app"
    root_lib = tmp_path / "libroot.so"
    nested_lib = tmp_path / "libnested.so"
    for item in (app, root_lib, nested_lib):
        _write_test_elf(item)
    monkeypatch.setattr(module.shutil, "which",
                        lambda name: "/usr/bin/readelf" if name == "readelf" else None)

    def runner(command, **kwargs):
        args = command[1:]
        target = command[-1]
        if args[:3] == ["-h", "-l", "-d"]:
            out = ("  Type: DYN (Position-Independent Executable file)\n"
                   f" 0x0000000000000001 (NEEDED) Shared library: [libroot.so]\n"
                   f" 0x000000000000000f (RPATH) Library rpath: [{tmp_path}]\n")
        elif args[0] == "-n" or args[0] == "--version-info":
            out = ""
        elif args[0] == "-d" and target == str(root_lib):
            out = (" 0x0000000000000001 (NEEDED) Shared library: [libnested.so]\n"
                   f" 0x000000000000000f (RPATH) Library rpath: [{tmp_path}]\n")
        elif args[0] == "-d":
            out = ""
        else:
            raise AssertionError(command)
        return subprocess.CompletedProcess(command, 0, out, "")

    monkeypatch.setattr(module.subprocess, "run", runner)
    info = inspect_elf(app)
    assert ("libroot.so", str(root_lib)) in info.resolved
    assert any(name == "libnested.so" and path == str(nested_lib)
               for _, name, path in info.transitive_resolved)
    assert not info.transitive_missing
    assert not info.transitive_unknown


def test_transitive_missing_dependency_prevents_native_strategy():
    report = analyze_elf_strategy(
        "/tmp/example",
        host_architecture="x86_64",
        inspector=lambda _: _elf(
            transitive_missing=("libnested.so required by /usr/lib/libroot.so",)
        ),
    )
    assert report.strategy == "container"
    assert report.missing == ("libnested.so required by /usr/lib/libroot.so",)


def test_incomplete_transitive_graph_never_claims_native():
    report = analyze_elf_strategy(
        "/tmp/example",
        host_architecture="x86_64",
        inspector=lambda _: _elf(transitive_unknown=("dependency graph node limit reached",)),
    )
    assert report.strategy == "unknown"



@pytest.mark.parametrize(
    ("interpreter_arch", "expected"),
    [(62, "compatible"), (183, "incompatible")],
)
def test_inspect_elf_validates_interpreter_architecture(
    tmp_path, monkeypatch, interpreter_arch, expected
):
    import struct
    import subprocess

    import distrobridge.inspection as module

    app = tmp_path / "app"
    interpreter = tmp_path / "ld-linux.so"
    _write_test_elf(app)
    header = bytearray(64)
    header[:4] = b"\x7fELF"
    header[4] = 2
    header[5] = 1
    struct.pack_into("<H", header, 16, 3)
    struct.pack_into("<H", header, 18, interpreter_arch)
    interpreter.write_bytes(header)
    monkeypatch.setattr(module.shutil, "which",
                        lambda name: "/usr/bin/readelf" if name == "readelf" else None)

    def runner(command, **kwargs):
        if command[1:4] == ["-h", "-l", "-d"]:
            out = f"  Type: DYN (Position-Independent Executable file)\n  [Requesting program interpreter: {interpreter}]\n"
        elif command[1] == "-n":
            out = ""
        else:
            raise AssertionError(command)
        return subprocess.CompletedProcess(command, 0, out, "")

    monkeypatch.setattr(module.subprocess, "run", runner)
    assert inspect_elf(app).interpreter_status == expected


def test_inspect_elf_reports_missing_interpreter(tmp_path, monkeypatch):
    import subprocess

    import distrobridge.inspection as module

    app = tmp_path / "app"
    _write_test_elf(app)
    absent = tmp_path / "missing-ld.so"
    monkeypatch.setattr(module.shutil, "which",
                        lambda name: "/usr/bin/readelf" if name == "readelf" else None)

    def runner(command, **kwargs):
        if command[1:4] == ["-h", "-l", "-d"]:
            out = f"  Type: DYN (Position-Independent Executable file)\n  [Requesting program interpreter: {absent}]\n"
        elif command[1] == "-n":
            out = ""
        else:
            raise AssertionError(command)
        return subprocess.CompletedProcess(command, 0, out, "")

    monkeypatch.setattr(module.subprocess, "run", runner)
    assert inspect_elf(app).interpreter_status == "missing"



def test_elf_strategy_emits_structured_preflight_checks():
    from distrobridge.dependency_resolution import X86_64_ISA_FLAGS, strategy_dict
    info = _elf(
        isa_level="x86-64-v2",
        isa_checked=True,
        interpreter="/lib64/ld-linux-x86-64.so.2",
        interpreter_status="compatible",
        transitive_resolved=(("/usr/lib/libroot.so", "libnested.so", "/usr/lib/libnested.so"),),
        version_checked=True,
    )
    report = analyze_elf_strategy(
        "/tmp/example", host_architecture="x86_64",
        inspector=lambda _: info,
        cpu_flags=set(X86_64_ISA_FLAGS["x86-64-v2"]),
    )
    checks = {item.name: item.status for item in report.checks}
    assert checks == {
        "architecture": "pass",
        "cpu_isa": "pass",
        "interpreter": "pass",
        "direct_libraries": "pass",
        "transitive_libraries": "pass",
        "symbol_versions": "pass",
    }
    payload = strategy_dict(report)
    assert payload["checks"][0]["name"] == "architecture"


def test_elf_preflight_preserves_unknown_and_failed_evidence():
    info = _elf(
        isa_level="x86-64-v3",
        isa_checked=True,
        interpreter="/lib64/ld.so",
        interpreter_status="unknown",
        transitive_unknown=("readelf timeout",),
        version_checked=False,
    )
    report = analyze_elf_strategy(
        "/tmp/example", host_architecture="x86_64",
        inspector=lambda _: info, cpu_flags=set(),
    )
    checks = {item.name: item.status for item in report.checks}
    assert checks["cpu_isa"] == "fail"
    assert checks["interpreter"] == "unknown"
    assert checks["transitive_libraries"] == "unknown"
    assert checks["symbol_versions"] == "unknown"



def test_transitive_symbol_version_mismatch_recommends_compatible_userspace():
    report = analyze_elf_strategy(
        "/tmp/example", host_architecture="x86_64",
        inspector=lambda _: _elf(
            transitive_version_missing=(("libnested.so", "NESTED_2.0"),)
        ),
    )
    assert report.strategy == "container"
    assert report.missing == ("libnested.so requires NESTED_2.0",)


def test_incomplete_transitive_symbol_versions_remain_unknown():
    report = analyze_elf_strategy(
        "/tmp/example", host_architecture="x86_64",
        inspector=lambda _: _elf(transitive_version_unknown=("libnested.so",)),
    )
    assert report.strategy == "unknown"
    assert report.unknown == ("libnested.so",)



def test_elf_preflight_inspects_target_once():
    calls = []
    report = analyze_elf_strategy(
        "/tmp/example", host_architecture="x86_64",
        inspector=lambda path: calls.append(path) or _elf(),
    )
    assert calls == ["/tmp/example"]
    assert report.checks



def test_missing_readelf_produces_unknown_preflight_checks():
    info = _elf(readelf_available=False, needed=(), resolved=())
    report = analyze_elf_strategy(
        "/tmp/example", host_architecture="x86_64", inspector=lambda _: info
    )
    checks = {item.name: item.status for item in report.checks}
    assert checks["architecture"] == "pass"
    assert checks["cpu_isa"] == "unknown"
    assert checks["interpreter"] == "unknown"
    assert checks["direct_libraries"] == "unknown"
    assert checks["transitive_libraries"] == "unknown"
    assert checks["symbol_versions"] == "unknown"
