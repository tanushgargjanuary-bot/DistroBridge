from __future__ import annotations

import os
import tempfile
import uuid
from pathlib import Path

import pytest

from distrobridge.app_diagnostics import diagnose_application
from distrobridge.apps import install_app_desktop, launch_application, register_fedora, remove_application
from distrobridge.containers import detect_container_engine
from distrobridge.fedora import (
    _container,
    create_fedora_environment,
    install_rpm,
    remove_fedora_environment,
    rpm_package_executables,
    run_fedora_application,
)
from distrobridge.rpm import inspect_rpm


@pytest.mark.skipif(
    os.environ.get("DISTROBRIDGE_REAL_FEDORA_TESTS") != "1",
    reason="Set DISTROBRIDGE_REAL_FEDORA_TESTS=1 to run real Fedora container tests",
)
def test_real_rootless_fedora_build_inspect_install_and_execute_rpm(tmp_path, monkeypatch):
    engine = detect_container_engine()
    if engine is None:
        pytest.fail("Real Fedora testing requested but no rootless container engine is available")
    if engine.kind != "podman":
        pytest.skip("Fedora environments currently require rootless Podman")

    name = f"fedora-smoke-{uuid.uuid4().hex[:10]}"
    environment = None
    try:
        environment = create_fedora_environment(engine, name, approved=True)
        installed = _container(
            engine, "exec", environment.container_name, "dnf", "install",
            "--assumeyes", "--setopt=install_weak_deps=False", "rpm-build", timeout=600,
        )
        assert installed.returncode == 0, installed.stderr

        with tempfile.TemporaryDirectory(prefix="distrobridge-rpm-smoke-") as directory:
            root = Path(directory)
            spec = root / "distrobridge-smoke.spec"
            host_rpm = root / "distrobridge-smoke-1.0-1.noarch.rpm"
            spec.write_text(
                "Name: distrobridge-smoke\n"
                "Version: 1.0\n"
                "Release: 1\n"
                "Summary: DistroBridge RPM integration smoke package\n"
                "License: MIT\n"
                "BuildArch: noarch\n\n"
                "%description\nDistroBridge integration smoke package.\n\n"
                "%install\n"
                "mkdir -p %{buildroot}/usr/bin\n"
                "printf '%s\\n' '#!/bin/sh' 'exit 0' > %{buildroot}/usr/bin/distrobridge-rpm-smoke\n"
                "chmod 0755 %{buildroot}/usr/bin/distrobridge-rpm-smoke\n\n"
                "%files\n/usr/bin/distrobridge-rpm-smoke\n",
                encoding="utf-8",
            )
            topdir = "/tmp/distrobridge-rpmbuild"
            copied = _container(
                engine, "cp", str(spec), f"{environment.container_name}:/tmp/distrobridge-smoke.spec",
            )
            assert copied.returncode == 0, copied.stderr
            made = _container(
                engine, "exec", environment.container_name, "mkdir", "-p",
                f"{topdir}/BUILD", f"{topdir}/BUILDROOT", f"{topdir}/RPMS",
                f"{topdir}/SOURCES", f"{topdir}/SPECS", f"{topdir}/SRPMS", timeout=30,
            )
            assert made.returncode == 0, made.stderr
            built = _container(
                engine, "exec", environment.container_name, "rpmbuild",
                "--define", f"_topdir {topdir}", "-bb", "/tmp/distrobridge-smoke.spec",
                timeout=300,
            )
            assert built.returncode == 0, built.stderr
            rpm_path = f"{topdir}/RPMS/noarch/distrobridge-smoke-1.0-1.noarch.rpm"
            copied_back = _container(
                engine, "cp", f"{environment.container_name}:{rpm_path}", str(host_rpm),
            )
            assert copied_back.returncode == 0, copied_back.stderr

            package = inspect_rpm(host_rpm)
            assert package.name == "distrobridge-smoke"
            assert package.architecture == "noarch"
            assert "/usr/bin/distrobridge-rpm-smoke" in package.files

            install_rpm(engine, environment.container_name, host_rpm, approved=True)
            candidates = rpm_package_executables(
                engine, environment.container_name, package.name,
            )
            assert candidates == ["/usr/bin/distrobridge-rpm-smoke"]
            assert run_fedora_application(
                engine, environment.container_name, candidates[0],
            ) == 0

            monkeypatch.setenv("XDG_DATA_HOME", str(tmp_path / "xdg"))
            registered = register_fedora(
                "rpm-smoke-app", "RPM Smoke App", name, candidates[0],
            )
            assert registered.backend == "fedora"
            assert launch_application("rpm-smoke-app") == 0

            desktop_app = install_app_desktop("rpm-smoke-app")
            assert desktop_app.desktop_entry
            assert Path(desktop_app.desktop_entry).is_file()
            findings = diagnose_application(desktop_app)
            assert not any(
                finding.code.startswith("FEDORA_")
                or finding.code == "WORKING_DIRECTORY_MISSING"
                for finding in findings
            )

            remove_application("rpm-smoke-app")
            assert not Path(desktop_app.desktop_entry).exists()
    finally:
        if environment is not None:
            remove_fedora_environment(engine, name, approved=True)
