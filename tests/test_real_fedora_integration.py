from __future__ import annotations

import os
import subprocess
import tempfile
import uuid
from pathlib import Path

import pytest

from distrobridge.containers import detect_container_engine
from distrobridge.fedora import (
    _container,
    create_fedora_environment,
    install_rpm,
    remove_fedora_environment,
    rpm_package_executables,
)
from distrobridge.rpm import inspect_rpm


@pytest.mark.skipif(
    os.environ.get("DISTROBRIDGE_REAL_FEDORA_TESTS") != "1",
    reason="Set DISTROBRIDGE_REAL_FEDORA_TESTS=1 to run real Fedora container tests",
)
def test_real_rootless_fedora_build_inspect_install_and_execute_rpm(monkeypatch):
    xdg_home = tempfile.TemporaryDirectory(prefix="distrobridge-xdg-")
    monkeypatch.setenv("XDG_DATA_HOME", xdg_home.name)
    engine = detect_container_engine()
    if engine is None:
        xdg_home.cleanup()
        pytest.fail("Real Fedora testing requested but no rootless container engine is available")
    if engine.kind != "podman":
        xdg_home.cleanup()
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

            from distrobridge.apps import (
                install_app_desktop,
                register_container,
                remove_application,
            )

            app_id = f"rpm-smoke-{uuid.uuid4().hex[:8]}"
            app = register_container(
                app_id, "RPM Smoke", name, candidates[0],
            )
            assert app.environment_family == "fedora"
            installed_app = install_app_desktop(app.app_id)
            desktop_path = Path(installed_app.desktop_entry or "")
            assert desktop_path.is_file()
            launcher = desktop_path.parent.parent / "launchers" / app.app_id
            assert launcher.is_file()
            launched = subprocess.run(
                [str(launcher)], capture_output=True, text=True, timeout=60, check=False,
            )
            assert launched.returncode == 0, launched.stderr
            remove_application(app.app_id)
            assert not desktop_path.exists()
    finally:
        if environment is not None:
            remove_fedora_environment(engine, name, approved=True)
        xdg_home.cleanup()
