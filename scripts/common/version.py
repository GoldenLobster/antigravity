"""Version parsing and comparison for Google Antigravity releases.

Google Antigravity App releases currently use `<semver>-<build_id>` identifiers
(for example `2.42.0-6194469217894400`), but upstream version schemes can evolve
to include pre-release tags, four-part numeric versions, or date-based builds.

This module compares versions deterministically without assuming strict SemVer
while still preserving proper SemVer precedence when pre-release tags appear.
"""

from __future__ import annotations

from dataclasses import dataclass
import re
from typing import Tuple

_TRAILING_BUILD_RE = re.compile(r"^(?P<version>.+?)-(?P<build>\d{6,})$")
_PRERELEASE_SPLIT_RE = re.compile(r"^(?P<core>\d+(?:\.\d+)*)(?:-(?P<pre>[0-9A-Za-z.]+))?$")
_TOKEN_RE = re.compile(r"\d+|[A-Za-z]+")


@dataclass(frozen=True)
class AntigravityVersion:
    """Structured representation of an Antigravity upstream release version."""

    raw: str
    version: str
    build_id: str | None = None

    @property
    def full_release_id(self) -> str:
        """Canonical `<version>-<build_id>` identifier when a build ID exists."""
        if self.build_id:
            return f"{self.version}-{self.build_id}"
        return self.version

    @property
    def rpm_version(self) -> str:
        """RPM-safe upstream version (tilde for pre-release, no hyphens)."""
        match = _PRERELEASE_SPLIT_RE.match(self.version)
        if not match:
            return re.sub(r"[^0-9A-Za-z.+~]", ".", self.version)
        core = match.group("core")
        pre = match.group("pre")
        if pre:
            return f"{core}~{re.sub(r'[^0-9A-Za-z.]', '.', pre)}"
        return core

    @property
    def deb_version(self) -> str:
        """Debian Policy compliant upstream version string."""
        return self.rpm_version

    @property
    def arch_pkgver(self) -> str:
        """Pacman PKGBUILD pkgver (hyphens are disallowed in pkgver)."""
        return self.version.replace("-", ".")

    def sort_key(self) -> Tuple:
        """Return a total-order comparison key.

        Precedence rules:
        1. Numeric core segments compared numerically (`2.42.0 > 2.9.0`).
        2. Stable release sorts higher than pre-release (`2.42.0 > 2.42.0-rc.1`).
        3. Pre-release tokens compared numerically when digits, lexically otherwise.
        4. Build ID compared numerically when present (`2.42.0-620... > 2.42.0-619...`).
        """
        match = _PRERELEASE_SPLIT_RE.match(self.version)
        if match:
            core_tuple = tuple(int(part) for part in match.group("core").split("."))
            pre = match.group("pre")
            if pre is None:
                pre_flag = 1  # stable beats pre-release
                pre_key: Tuple = ()
            else:
                pre_flag = 0
                pre_key = tuple(
                    (0, int(tok)) if tok.isdigit() else (1, tok.lower())
                    for tok in _TOKEN_RE.findall(pre)
                )
        else:
            # Fallback for non-standard upstream version strings
            tokens = _TOKEN_RE.findall(self.version)
            core_tuple = tuple(
                (0, int(tok)) if tok.isdigit() else (1, tok.lower())
                for tok in tokens
            )
            pre_flag = 1
            pre_key = ()

        build_key = int(self.build_id) if (self.build_id and self.build_id.isdigit()) else -1
        return (core_tuple, pre_flag, pre_key, build_key)

    def __lt__(self, other: object) -> bool:
        if not isinstance(other, AntigravityVersion):
            return NotImplemented
        return self.sort_key() < other.sort_key()

    def __le__(self, other: object) -> bool:
        if not isinstance(other, AntigravityVersion):
            return NotImplemented
        return self.sort_key() <= other.sort_key()

    def __gt__(self, other: object) -> bool:
        if not isinstance(other, AntigravityVersion):
            return NotImplemented
        return self.sort_key() > other.sort_key()

    def __ge__(self, other: object) -> bool:
        if not isinstance(other, AntigravityVersion):
            return NotImplemented
        return self.sort_key() >= other.sort_key()


def parse_version(raw: str, build_id: str | None = None) -> AntigravityVersion:
    """Parse a version string such as `2.42.0` or `2.42.0-6194469217894400`."""
    cleaned = raw.strip().lstrip("vV")
    if not cleaned:
        raise ValueError("Version string must not be empty")

    if build_id is not None:
        cleaned_build = build_id.strip() or None
        return AntigravityVersion(raw=raw.strip(), version=cleaned, build_id=cleaned_build)

    match = _TRAILING_BUILD_RE.match(cleaned)
    if match:
        return AntigravityVersion(
            raw=raw.strip(),
            version=match.group("version"),
            build_id=match.group("build"),
        )

    return AntigravityVersion(raw=raw.strip(), version=cleaned, build_id=None)


def compare_versions(a: str, b: str, build_a: str | None = None, build_b: str | None = None) -> int:
    """Compare two versions. Returns -1 if a < b, 0 if equal, 1 if a > b."""
    va = parse_version(a, build_a)
    vb = parse_version(b, build_b)
    if va < vb:
        return -1
    if va > vb:
        return 1
    return 0


def is_newer_release(
    candidate_version: str,
    candidate_build: str | None,
    current_version: str | None,
    current_build: str | None = None,
) -> bool:
    """Return True if candidate represents a newer release than current."""
    if not current_version:
        return True
    return compare_versions(candidate_version, current_version, candidate_build, current_build) > 0
