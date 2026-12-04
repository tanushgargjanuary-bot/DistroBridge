from __future__ import annotations

import os
import uuid

import pytest

from distrobridge.containers import detect_container_engine
from distrobridge.fedora import (
    _container,
    create_fedora_environment,
    remove_fedora_environment,
    run_fedora_application,
)


@pytest.mark.skipif(
    os.environ.get("DISTROBRIDGE_REAL_FEDORA_TESTS") != "1",
    reason="Set DISTROBRIDGE_REAL_FEDORA_TESTS=1 to run real Fedora container tests",
)
def test_real_rootless_fedora_package_install_and_execution():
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
            "--assumeyes", "--setopt=install_weak_deps=False", "hello", timeout=600,
        )
        assert installed.returncode == 0, installed.stderr
        verified = _container(
            engine, "exec", environment.container_name, "rpm", "-q", "hello", timeout=30,
        )
        assert verified.returncode == 0, verified.stderr
        assert run_fedora_application(
            engine, environment.container_name, "/usr/bin/hello",
        ) == 0
    finally:
        if environment is not None:
            remove_fedora_environment(engine, name, approved=True)
