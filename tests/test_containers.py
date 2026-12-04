from __future__ import annotations
import subprocess
import pytest
from distrobridge.containers import ContainerEngine,create_environment,environment_container_name,run_application
def test_environment_name_is_stable_and_safe():
    name=environment_container_name("Debian Stable")
    assert name==environment_container_name("Debian Stable") and name.startswith("distrobridge-debian-stable-")
def test_create_environment_uses_restricted_rootless_options(monkeypatch):
    calls=[]
    def fake_run(command,timeout=30):
        calls.append(command)
        if "inspect" in command:return subprocess.CompletedProcess(command,1,"","not found")
        return subprocess.CompletedProcess(command,0,"container-id","")
    monkeypatch.setattr("distrobridge.containers._run",fake_run)
    environment=create_environment(ContainerEngine("/usr/bin/podman","podman","5.0",True),"debian-stable",approved=True)
    command=calls[-1]
    assert environment.running and "--cap-drop=ALL" in command
    assert "--security-opt=no-new-privileges" in command and "--network=bridge" in command
    assert "--userns=keep-id" in command and not any("privileged" in item for item in command)
def test_run_application_rejects_untrusted_path():
    engine=ContainerEngine("/usr/bin/podman","podman","5.0",True)
    with pytest.raises(ValueError):run_application(engine,"distrobridge-test","/etc/passwd")
