from distrobridge.dependency_resolution import analyze_elf_strategy
from distrobridge.inspection import ElfInfo


def test_elf_endianness_mismatch_is_blocked(monkeypatch):
    import distrobridge.dependency_resolution as resolution

    monkeypatch.setattr(resolution.sys, "byteorder", "little")
    info = ElfInfo(64, "big", "x86_64", None, (), True, True, "ET_EXEC")
    report = analyze_elf_strategy(
        "/tmp/fake", host_architecture="x86_64", inspector=lambda _: info
    )
    assert report.strategy == "blocked"
    assert "byte order" in report.reasons[0]
    assert report.checks[0].status == "fail"


def test_unvalidated_elf_class_stays_unknown():
    info = ElfInfo(32, "little", "x86_64", None, (), True, True, "ET_EXEC")
    report = analyze_elf_strategy(
        "/tmp/fake", host_architecture="x86_64", inspector=lambda _: info
    )
    assert report.strategy == "unknown"
    assert "ELF class" in report.unknown[0]
    assert report.checks[0].status == "unknown"


def test_32bit_x86_compatibility_remains_unknown():
    info = ElfInfo(32, "little", "x86", None, (), True, True, "ET_EXEC")
    report = analyze_elf_strategy(
        "/tmp/fake", host_architecture="x86_64", inspector=lambda _: info
    )
    assert report.strategy == "unknown"
    assert "multilib" in report.reasons[0]
