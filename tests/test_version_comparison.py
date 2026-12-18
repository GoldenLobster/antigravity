"""Tests for version parsing, comparison, and distribution version formatting."""

from __future__ import annotations

import pytest

from scripts.common.version import compare_versions, is_newer_release, parse_version


def test_parse_version_with_embedded_build_id() -> None:
    v = parse_version("2.42.0-6194469217894400")
    assert v.version == "2.42.0"
    assert v.build_id == "6194469217894400"
    assert v.full_release_id == "2.42.0-6194469217894400"
    assert v.rpm_version == "2.42.0"
    assert v.deb_version == "2.42.0"
    assert v.arch_pkgver == "2.42.0"


def test_parse_version_strips_leading_v() -> None:
    v = parse_version("v2.43.1", build_id="7000000000000000")
    assert v.version == "2.43.1"
    assert v.build_id == "7000000000000000"


def test_numeric_semver_ordering() -> None:
    assert compare_versions("2.42.0", "2.9.0") == 1
    assert compare_versions("2.9.0", "2.42.0") == -1
    assert compare_versions("2.42.0", "2.42.0") == 0


def test_same_version_newer_build_id() -> None:
    assert compare_versions(
        "2.42.0", "2.42.0", build_a="6200000000000000", build_b="6194469217894400"
    ) == 1
    assert is_newer_release("2.42.0", "6200000000000000", "2.42.0", "6194469217894400") is True
    assert is_newer_release("2.42.0", "6194469217894400", "2.42.0", "6194469217894400") is False


def test_prerelease_sorts_before_stable_and_formats_safely() -> None:
    assert compare_versions("2.43.0-rc.1", "2.43.0") == -1
    assert compare_versions("2.43.0-rc.2", "2.43.0-rc.1") == 1
    pre = parse_version("2.43.0-rc.1")
    assert pre.rpm_version == "2.43.0~rc.1"
    assert pre.deb_version == "2.43.0~rc.1"
    assert pre.arch_pkgver == "2.43.0.rc.1"


def test_four_part_and_initial_release() -> None:
    assert compare_versions("2.42.0.1", "2.42.0") == 1
    assert is_newer_release("2.42.0", "6194469217894400", None, None) is True


def test_empty_version_raises() -> None:
    with pytest.raises(ValueError):
        parse_version("   ")
