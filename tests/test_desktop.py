from __future__ import annotations

import os
from pathlib import Path

import pytest

from distrobridge.desktop import install_desktop_entry, remove_desktop_entry
from distrobridge.registry import Application


def _app(**changes):
    values = {
        "app_id": "demo-app",
        "name": 'Demo "App" % Test',
        "backend": "native",
        "artifact_path": "/tmp/demo",
    }
    values.update(changes)
    return Application(**values)


def test_desktop_entry_and_wrapper_are_created_safely(tmp_path, monkeypatch):
    data_home = tmp_path / "xdg-data"
    monkeypatch.setenv("XDG_DATA_HOME", str(data_home))
    icon = tmp_path / "icon.png"
    icon.write_bytes(b"\x89PNG\r\n\x1a\n" + b"test")
    app = _app(terminal=True)
    desktop, managed_icon = install_desktop_entry(app, icon_source=str(icon))
    entry = Path(desktop).read_text(encoding="utf-8")
    wrapper = data_home / "distrobridge" / "launchers" / app.app_id
    script = wrapper.read_text(encoding="utf-8")
    assert 'Name=Demo "App" % Test' in entry
    assert "Terminal=true" in entry
    assert "X-DistroBridge-Id=demo-app" in entry
    assert "apps launch demo-app" in script
    assert "# X-DistroBridge-Managed=true" in script
    assert Path(managed_icon).read_bytes().startswith(b"\x89PNG\r\n\x1a\n")
    assert os.access(wrapper, os.X_OK)


def test_remove_only_owned_desktop_assets(tmp_path, monkeypatch):
    monkeypatch.setenv("XDG_DATA_HOME", str(tmp_path / "xdg"))
    app = _app()
    desktop, _ = install_desktop_entry(app)
    wrapper = Path(desktop).parent.parent / "distrobridge" / "launchers" / app.app_id
    remove_desktop_entry(app)
    assert not Path(desktop).exists()
    assert not wrapper.exists()


def test_unrelated_desktop_entry_is_never_overwritten(tmp_path, monkeypatch):
    monkeypatch.setenv("XDG_DATA_HOME", str(tmp_path / "xdg"))
    app = _app()
    target = tmp_path / "xdg" / "applications" / "demo-app.desktop"
    target.parent.mkdir(parents=True)
    target.write_text("[Desktop Entry]\nName=User Entry\n", encoding="utf-8")
    with pytest.raises(FileExistsError):
        install_desktop_entry(app)
    assert "User Entry" in target.read_text(encoding="utf-8")


def test_svg_external_resource_rejected(tmp_path, monkeypatch):
    monkeypatch.setenv("XDG_DATA_HOME", str(tmp_path / "xdg"))
    icon = tmp_path / "unsafe.svg"
    icon.write_text('<svg xmlns="http://www.w3.org/2000/svg"><image href="https://bad.invalid/x"/></svg>', encoding="utf-8")
    with pytest.raises(ValueError, match="external"):
        install_desktop_entry(_app(), icon_source=str(icon))


def test_symlinked_desktop_entry_rejected(tmp_path, monkeypatch):
    monkeypatch.setenv("XDG_DATA_HOME", str(tmp_path / "xdg"))
    app = _app()
    applications = tmp_path / "xdg" / "applications"
    applications.mkdir(parents=True)
    target = tmp_path / "user.desktop"
    target.write_text("user", encoding="utf-8")
    (applications / "demo-app.desktop").symlink_to(target)
    with pytest.raises(ValueError, match="symlink"):
        install_desktop_entry(app)
    assert target.read_text(encoding="utf-8") == "user"


def test_unowned_icon_is_never_overwritten(tmp_path, monkeypatch):
    monkeypatch.setenv("XDG_DATA_HOME", str(tmp_path / "xdg"))
    icons = tmp_path / "xdg" / "distrobridge" / "icons"
    icons.mkdir(parents=True)
    existing = icons / "demo-app.png"
    existing.write_bytes(b"user-owned")
    icon = tmp_path / "valid.png"
    icon.write_bytes(b"\x89PNG\r\n\x1a\n")
    with pytest.raises(FileExistsError, match="not owned"):
        install_desktop_entry(_app(), icon_source=str(icon))
    assert existing.read_bytes() == b"user-owned"


def test_svg_event_handler_rejected(tmp_path, monkeypatch):
    monkeypatch.setenv("XDG_DATA_HOME", str(tmp_path / "xdg"))
    icon = tmp_path / "event.svg"
    icon.write_text(
        '<svg xmlns="http://www.w3.org/2000/svg" onload="alert(1)"></svg>',
        encoding="utf-8",
    )
    with pytest.raises(ValueError, match="event handlers"):
        install_desktop_entry(_app(), icon_source=str(icon))


def test_svg_doctype_rejected(tmp_path, monkeypatch):
    monkeypatch.setenv("XDG_DATA_HOME", str(tmp_path / "xdg"))
    icon = tmp_path / "doctype.svg"
    icon.write_text(
        '<!DOCTYPE svg><svg xmlns="http://www.w3.org/2000/svg"></svg>',
        encoding="utf-8",
    )
    with pytest.raises(ValueError, match="entities"):
        install_desktop_entry(_app(), icon_source=str(icon))
