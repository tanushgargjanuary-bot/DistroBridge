"""Debian package version ordering (dpkg-compatible comparison)."""
from __future__ import annotations

import re

_VERSION_RE = re.compile(r"^(?:(?P<epoch>[0-9]+):)?(?P<upstream>[0-9][A-Za-z0-9.+:~\-]*?)(?:-(?P<revision>[A-Za-z0-9+.~]+))?$")


def _order(char: str | None) -> int:
    if char == "~":
        return -1
    if char is None:
        return 0
    if char.isalpha():
        return ord(char)
    return ord(char) + 256


def _verrevcmp(left: str, right: str) -> int:
    """Compare upstream/revision components using dpkg's verrevcmp ordering."""
    i = j = 0
    while i < len(left) or j < len(right):
        while (i < len(left) and not left[i].isdigit()) or (
            j < len(right) and not right[j].isdigit()
        ):
            a = left[i] if i < len(left) and not left[i].isdigit() else None
            b = right[j] if j < len(right) and not right[j].isdigit() else None
            oa, ob = _order(a), _order(b)
            if oa != ob:
                return -1 if oa < ob else 1
            if a is not None:
                i += 1
            if b is not None:
                j += 1

        while i < len(left) and left[i] == "0":
            i += 1
        while j < len(right) and right[j] == "0":
            j += 1

        first_difference = 0
        while i < len(left) and j < len(right) and left[i].isdigit() and right[j].isdigit():
            if first_difference == 0:
                first_difference = ord(left[i]) - ord(right[j])
            i += 1
            j += 1

        if i < len(left) and left[i].isdigit():
            return 1
        if j < len(right) and right[j].isdigit():
            return -1
        if first_difference:
            return -1 if first_difference < 0 else 1

    return 0


def compare_debian_versions(left: str, right: str) -> int:
    """Return -1, 0 or 1 according to Debian Policy version ordering."""
    def parse(value: str) -> tuple[int, str, str]:
        if ":" in value:
            epoch_text, separator, remainder = value.partition(":")
            if (
                not separator or not epoch_text.isdigit() or not remainder
                or not remainder[0].isdigit() or ":" in remainder
            ):
                raise ValueError(f"Invalid Debian version: {value!r}")
        match = _VERSION_RE.fullmatch(value)
        if not match:
            raise ValueError(f"Invalid Debian version: {value!r}")
        epoch = int(match.group("epoch") or "0")
        upstream = match.group("upstream")
        revision = match.group("revision") or "0"
        return epoch, upstream, revision

    left_epoch, left_upstream, left_revision = parse(left)
    right_epoch, right_upstream, right_revision = parse(right)
    if left_epoch != right_epoch:
        return -1 if left_epoch < right_epoch else 1
    result = _verrevcmp(left_upstream, right_upstream)
    if result:
        return result
    return _verrevcmp(left_revision, right_revision)


def satisfies_debian_version(installed: str, operator: str, required: str) -> bool:
    """Evaluate a Debian version relation against an installed package version."""
    comparison = compare_debian_versions(installed, required)
    return {
        "<<": comparison < 0,
        "<=": comparison <= 0,
        "=": comparison == 0,
        ">=": comparison >= 0,
        ">>": comparison > 0,
    }[operator]
