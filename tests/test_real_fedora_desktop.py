from __future__ import annotations

import os
import uuid

import pytest

from distrobridge.containers import _container, detect_container_engine
from distrobridge.fedora import (
    create_fedora_environment,
    remove_fedora_environment,
    run_fedora_application,
)


@pytest.mark.skipif(
    os.environ.get("DISTROBRIDGE_REAL_FEDORA_DESKTOP_TESTS") != "1",
    reason="Set DISTROBRIDGE_REAL_FEDORA_DESKTOP_TESTS=1 on a live Wayland/PipeWire desktop",
)
def test_real_fedora_wayland_and_pipewire_protocol_connections():
    engine = detect_container_engine()
    if engine is None or engine.kind != "podman":
        pytest.fail("Real Fedora desktop testing requires rootless Podman")

    name = f"fedora-desktop-{uuid.uuid4().hex[:10]}"
    environment = None
    try:
        environment = create_fedora_environment(
            engine, name, approved=True, wayland=True, pipewire=True,
        )
        installed = _container(
            engine, "exec", environment.container_name, "dnf", "install",
            "--assumeyes", "--setopt=install_weak_deps=False",
            "wayland-utils", "pipewire-utils", timeout=600,
        )
        if installed.returncode != 0:
            pytest.fail(
                f"Installing Fedora Wayland/PipeWire clients failed:\n"
                f"{installed.stdout}\n{installed.stderr}"
            )

        wayland_status = run_fedora_application(
            engine, environment.container_name, "/usr/bin/wayland-info",
        )
        assert wayland_status == 0, "wayland-info could not connect to the host compositor"

        pipewire_status = run_fedora_application(
            engine, environment.container_name, "/usr/bin/pw-cli", ["info", "0"],
        )
        assert pipewire_status == 0, "pw-cli could not connect to the host PipeWire server"
    finally:
        if environment is not None:
            remove_fedora_environment(engine, name, approved=True)
