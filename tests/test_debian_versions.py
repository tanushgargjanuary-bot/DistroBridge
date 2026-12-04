from __future__ import annotations

import shutil
import subprocess

import pytest

from distrobridge.debian_versions import compare_debian_versions, satisfies_debian_version


@pytest.mark.parametrize(
    ("left", "right", "expected"),
    [
        ("1.0~rc1", "1.0", -1),
        ("1.0~~", "1.0~", -1),
        ("1.0-1", "1.0-2", -1),
        ("1.0", "1.0-0", 0),
        ("1.01", "1.1", 0),
        ("2:1.0", "1:9.9", 1),
        ("1.0+git1", "1.0", 1),
        ("1.0-1+b1", "1.0-1", 1),
        ("1.0", "1.0", 0),
    ],
)
def test_compare_debian_versions(left, right, expected):
    assert compare_debian_versions(left, right) == expected


@pytest.mark.parametrize(
    ("installed", "operator", "required", "expected"),
    [
        ("2.36-9", ">=", "2.34", True),
        ("2.36-9", ">>", "2.36-9", False),
        ("2.36-9", "<<", "2.37", True),
        ("2.36-9", "=", "2.36-9", True),
        ("1.0~rc1", ">=", "1.0", False),
    ],
)
def test_debian_version_relations(installed, operator, required, expected):
    assert satisfies_debian_version(installed, operator, required) is expected


@pytest.mark.parametrize("value", ["", "abc", "1:", "1:foo", "1.0:2", "-1.0", "1.0-!"])
def test_reject_invalid_debian_versions(value):
    with pytest.raises(ValueError):
        compare_debian_versions(value, "1.0")


def test_reject_invalid_required_debian_version():
    with pytest.raises(ValueError):
        compare_debian_versions("1.0", "not-a-version")


@pytest.mark.skipif(shutil.which("dpkg") is None, reason="dpkg is unavailable")
@pytest.mark.parametrize(
    ("left", "right"),
    [
        ("1.0~rc1", "1.0"),
        ("1.0~~", "1.0~"),
        ("1.0-1", "1.0-2"),
        ("1.0", "1.0-0"),
        ("1.01", "1.1"),
        ("2:1.0", "1:9.9"),
        ("1.0+git1", "1.0"),
        ("1.0-1+b1", "1.0-1"),
        ("1.0a", "1.0+"),
    ],
)
def test_comparator_matches_system_dpkg(left, right):
    less = subprocess.run(
        ["dpkg", "--compare-versions", left, "lt", right], check=False
    ).returncode == 0
    greater = subprocess.run(
        ["dpkg", "--compare-versions", left, "gt", right], check=False
    ).returncode == 0
    expected = -1 if less else 1 if greater else 0
    assert compare_debian_versions(left, right) == expected
