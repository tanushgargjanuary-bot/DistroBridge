from __future__ import annotations

import subprocess

import pytest

from distrobridge.containers import (
    ContainerEngine,
    create_environment,
    environment_container_name,
    run_application,
)


def test_environment_name_is_stable_and_safe():
    name = environment_container_name("Debian Stable")
    assert name == environment_container_name("Debian Stable")
    assert name.startswith("distrobridge-debian-stable-")


def test_create_environment_uses_restricted_rootless_options(monkeypatch):
    calls = []

    def fake_run(command, timeout=30):
        calls.append(command)
        if "inspect" in command:
            return subprocess.CompletedProcess(command, 1, "", "not found")
        if "exec" in command:
            return subprocess.CompletedProcess(command, 0, "ID=debian\n", "")
        return subprocess.CompletedProcess(command, 0, "container-id", "")

    monkeypatch.setattr("distrobridge.containers._run", fake_run)
    engine = ContainerEngine("/usr/bin/podman", "podman", "5.0", True)
    environment = create_environment(engine, "debian-stable", approved=True)
    create_command = next(command for command in calls if "run" in command)
    assert environment.running
    assert "--cap-drop=ALL" in create_command
    assert "--cap-add=CHOWN,DAC_OVERRIDE,FOWNER,FSETID,SETGID,SETUID" in create_command
    assert "--security-opt=no-new-privileges" in create_command
    assert "--network=bridge" in create_command
    assert "--userns=keep-id" in create_command
    assert not any("privileged" in item for item in create_command)


def test_run_application_rejects_untrusted_path():
    engine = ContainerEngine("/usr/bin/podman", "podman", "5.0", True)
    with pytest.raises(ValueError):
        run_application(engine, "distrobridge-test", "/etc/passwd")
