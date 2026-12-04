from __future__ import annotations

import os
import uuid

import pytest

from distrobridge.containers import (
    create_environment,
    detect_container_engine,
    remove_environment,
    _container,
)


@pytest.mark.skipif(
    os.environ.get("DISTROBRIDGE_REAL_CONTAINER_TESTS") != "1",
    reason="Set DISTROBRIDGE_REAL_CONTAINER_TESTS=1 to run real rootless container tests",
)
def test_real_rootless_debian_environment_lifecycle():
    engine = detect_container_engine()
    if engine is None:
        pytest.skip("No supported rootless Podman or Docker engine is available")
    name = f"phase7-smoke-{uuid.uuid4().hex[:10]}"
    environment = create_environment(engine, name, approved=True)
    try:
        result = _container(
            engine, "exec", environment.container_name, "cat", "/etc/os-release",
            timeout=20,
        )
        assert result.returncode == 0
        assert "ID=debian" in result.stdout
    finally:
        remove_environment(engine, name, approved=True)
