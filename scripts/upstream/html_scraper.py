"""Isolated HTML fallback scraper for `https://antigravity.google/download`.

This module is strictly a fallback when the primary structured YAML manifest
(`manifest_client.py`) and official Markdown documentation (`docs_parser.py`)
are unavailable or change format.

It matches ONLY official `antigravity-public/antigravity-hub` Antigravity App
archives and intentionally ignores:
- Antigravity IDE (`edgedl.me.gvt1.com/.../Antigravity%20IDE.tar.gz`)
- Legacy Antigravity 1.x APT/YUM repositories (`pkg.dev`)
- Antigravity CLI (`antigravity-cli-auto-updater`)
"""

from __future__ import annotations

from dataclasses import dataclass
import re
from typing import Dict
import urllib.request

DOWNLOAD_PAGE_URL = "https://antigravity.google/download"

_APP_URL_RE = re.compile(
    r"https://storage\.googleapis\.com/antigravity-public/antigravity-hub/"
    r"(?P<version>[0-9A-Za-z.+_-]+)-(?P<build>\d{6,})/"
    r"(?P<platform>linux-x64|linux-arm)/Antigravity\.tar\.gz"
)

_PLATFORM_TO_ARCH = {
    "linux-x64": "x86_64",
    "linux-arm": "aarch64",
}


@dataclass(frozen=True)
class ScrapedRelease:
    """Release information extracted from the official download HTML page."""

    version: str
    build_id: str
    tarball_urls: Dict[str, str]
    source_url: str


def scrape_download_html(
    html_text: str,
    source_url: str = DOWNLOAD_PAGE_URL,
) -> ScrapedRelease:
    """Extract Antigravity App Linux `.tar.gz` URLs from download page HTML."""
    found: Dict[str, tuple[str, str, str]] = {}

    for match in _APP_URL_RE.finditer(html_text):
        arch = _PLATFORM_TO_ARCH[match.group("platform")]
        if arch not in found:
            found[arch] = (match.group("version"), match.group("build"), match.group(0))

    if not found:
        raise ValueError("No official Antigravity App Linux tarball URLs found in download HTML")

    version_pairs = {(v, b) for v, b, _ in found.values()}
    if len(version_pairs) != 1:
        raise ValueError(f"Multiple conflicting versions found in HTML: {version_pairs}")

    (version, build_id) = next(iter(version_pairs))
    return ScrapedRelease(
        version=version,
        build_id=build_id,
        tarball_urls={arch: url for arch, (_, _, url) in found.items()},
        source_url=source_url,
    )


def fetch_scraped_release(
    url: str = DOWNLOAD_PAGE_URL,
    timeout: int = 20,
    user_agent: str = "linux-antigravity-release-checker/1.0",
) -> ScrapedRelease:
    """Fetch `https://antigravity.google/download` and parse Antigravity App Linux links."""
    if not url.startswith("https://"):
        raise ValueError(f"Refusing non-HTTPS URL: {url!r}")
    req = urllib.request.Request(url, headers={"User-Agent": user_agent})
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        html_text = resp.read().decode("utf-8", errors="replace")
    return scrape_download_html(html_text, source_url=url)
