from __future__ import annotations

import json

import pytest

from distrobridge.registry import (
    Application,
    get_application,
    load_registry,
    register_application,
    save_registry,
    unregister_application,
)


def test_registry_round_trip_and_private_permissions(tmp_path):
    path = tmp_path / "data" / "apps.json"
    app = Application(
        "demo.app", "Demo App", "native", artifact_path="/tmp/demo",
        arguments=("--flag", "two words"), terminal=True,
    )
    register_application(app, path)
    loaded = get_application("demo.app", path)
    assert loaded == app
    assert path.stat().st_mode & 0o777 == 0o600
    assert load_registry(path) == {"demo.app": app}


def test_duplicate_id_rejected(tmp_path):
    path = tmp_path / "apps.json"
    app = Application("demo", "Demo", "native", artifact_path="/tmp/demo")
    register_application(app, path)
    with pytest.raises(FileExistsError):
        register_application(app, path)


@pytest.mark.parametrize("app_id", ["../escape", "Upper", "", "x" * 81, "bad/id"])
def test_unsafe_application_ids_rejected(tmp_path, app_id):
    path = tmp_path / "apps.json"
    app = Application(app_id, "Demo", "native", artifact_path="/tmp/demo")
    with pytest.raises(ValueError):
        register_application(app, path)


def test_malformed_registry_is_preserved_and_not_overwritten(tmp_path):
    path = tmp_path / "apps.json"
    path.write_text("{broken", encoding="utf-8")
    with pytest.raises(ValueError, match="preserved"):
        save_registry({}, path)
    assert path.read_text(encoding="utf-8") == "{broken"


def test_unknown_schema_rejected(tmp_path):
    path = tmp_path / "apps.json"
    path.write_text(json.dumps({"schema_version": 99, "applications": {}}), encoding="utf-8")
    with pytest.raises(ValueError, match="schema"):
        load_registry(path)


def test_registry_symlink_rejected(tmp_path):
    target = tmp_path / "target.json"
    target.write_text('{"schema_version":1,"applications":{}}', encoding="utf-8")
    link = tmp_path / "apps.json"
    link.symlink_to(target)
    with pytest.raises(ValueError, match="symlink"):
        save_registry({}, link)


def test_unregister_removes_only_registry_record(tmp_path):
    path = tmp_path / "apps.json"
    payload = tmp_path / "payload"
    payload.write_text("keep", encoding="utf-8")
    app = Application("demo", "Demo", "native", artifact_path=str(payload))
    register_application(app, path)
    assert unregister_application("demo", path) == app
    assert payload.read_text(encoding="utf-8") == "keep"
    assert load_registry(path) == {}


def test_relative_native_artifact_path_rejected(tmp_path):
    app = Application("relative", "Relative", "native", artifact_path="../outside")
    with pytest.raises(ValueError, match="absolute"):
        register_application(app, tmp_path / "apps.json")


def test_container_executable_path_traversal_rejected(tmp_path):
    app = Application(
        "escape", "Escape", "container",
        environment="debian-stable", executable="/usr/bin/../etc/passwd",
    )
    with pytest.raises(ValueError, match="allowed absolute"):
        register_application(app, tmp_path / "apps.json")


def test_legacy_container_registry_record_defaults_to_debian(tmp_path):
    path = tmp_path / "apps.json"
    path.write_text(json.dumps({
        "schema_version": 1,
        "applications": {
            "legacy": {
                "app_id": "legacy",
                "name": "Legacy",
                "backend": "container",
                "environment": "debian-stable",
                "executable": "/usr/bin/demo",
            }
        },
    }), encoding="utf-8")
    assert load_registry(path)["legacy"].environment_family == "debian"


@pytest.mark.parametrize("family", ["arch", "ubuntu", ""])
def test_unsupported_container_environment_family_rejected(tmp_path, family):
    app = Application(
        "bad-family", "Bad Family", "container",
        environment="demo", environment_family=family, executable="/usr/bin/demo",
    )
    with pytest.raises(ValueError, match="family"):
        register_application(app, tmp_path / "apps.json")


def test_native_application_cannot_declare_container_family(tmp_path):
    app = Application(
        "native-family", "Native", "native",
        artifact_path="/tmp/demo", environment_family="fedora",
    )
    with pytest.raises(ValueError, match="Native applications"):
        register_application(app, tmp_path / "apps.json")
