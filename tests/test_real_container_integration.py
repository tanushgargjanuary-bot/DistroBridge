from __future__ import annotations

import os
import uuid

import pytest

from distrobridge.containers import (
    _container,
    create_environment,
    detect_container_engine,
    remove_environment,
)


@pytest.mark.skipif(
    os.environ.get("DISTROBRIDGE_REAL_CONTAINER_TESTS") != "1",
    reason="Set DISTROBRIDGE_REAL_CONTAINER_TESTS=1 to run real rootless container tests",
)
def test_real_rootless_debian_environment_lifecycle():
    engine = detect_container_engine()
    if engine is None:
        pytest.fail(
            "Real-container testing was explicitly requested, but no supported rootless "
            "Podman or Docker engine is available."
        )
    assert engine.rootless is True
    name = f"phase9-smoke-{uuid.uuid4().hex[:10]}"
    environment = create_environment(engine, name, approved=True)
    try:
        result = _container(
            engine, "exec", environment.container_name, "cat", "/etc/os-release",
            timeout=20,
        )
        assert result.returncode == 0
        assert "ID=debian" in result.stdout
        uid = _container(
            engine, "exec", "--user", "65534:65534", environment.container_name,
            "id", "-u", timeout=20,
        )
        assert uid.returncode == 0
        assert uid.stdout.strip() == "65534"
    finally:
        remove_environment(engine, name, approved=True)
