from __future__ import annotations

import os
from pathlib import Path
import subprocess


ROOT = Path(__file__).resolve().parents[1]


def _run(script: str, prefix: Path) -> subprocess.CompletedProcess[str]:
    env = os.environ.copy()
    env["DISTROBRIDGE_PREFIX"] = str(prefix)
    return subprocess.run(
        ["sh", str(ROOT / script)],
        cwd=ROOT,
        env=env,
        capture_output=True,
        text=True,
        timeout=30,
        check=False,
    )


def test_user_install_launch_and_uninstall(tmp_path):
    prefix = tmp_path / "user-local"
    installed = _run("install.sh", prefix)
    assert installed.returncode == 0, installed.stderr

    executable = prefix / "bin" / "distrobridge"
    assert executable.is_file()
    assert executable.stat().st_mode & 0o111
    version = subprocess.run(
        [str(executable), "--version"], capture_output=True, text=True,
        timeout=15, check=False,
    )
    assert version.returncode == 0
    assert "DistroBridge 0.8.0" in version.stdout

    # Reinstallation is supported and keeps the launcher functional.
    repeated = _run("install.sh", prefix)
    assert repeated.returncode == 0, repeated.stderr
    assert subprocess.run(
        [str(executable), "--version"], capture_output=True, text=True,
        timeout=15, check=False,
    ).returncode == 0

    removed = _run("uninstall.sh", prefix)
    assert removed.returncode == 0, removed.stderr
    assert not executable.exists()
    assert not (prefix / "lib" / "distrobridge").exists()


def test_installer_refuses_unowned_installation(tmp_path):
    prefix = tmp_path / "user-local"
    target = prefix / "lib" / "distrobridge"
    target.mkdir(parents=True)
    sentinel = target / "keep.txt"
    sentinel.write_text("user data", encoding="utf-8")
    result = _run("install.sh", prefix)
    assert result.returncode != 0
    assert sentinel.read_text(encoding="utf-8") == "user data"


def test_uninstaller_refuses_unowned_launcher(tmp_path):
    prefix = tmp_path / "user-local"
    binary = prefix / "bin" / "distrobridge"
    binary.parent.mkdir(parents=True)
    binary.write_text("#!/bin/sh\necho user command\n", encoding="utf-8")
    result = _run("uninstall.sh", prefix)
    assert result.returncode != 0
    assert binary.exists()
