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
