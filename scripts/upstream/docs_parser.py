"""Secondary structured release detector using Google's official Getting Started Markdown.

Google serves a raw Markdown mirror of its official documentation at:
    https://antigravity.google/docs/getting-started.md

Under the `### Antigravity App` Linux section, this document embeds direct HTTPS
links to both `linux-x64/Antigravity.tar.gz` and `linux-arm/Antigravity.tar.gz`
hosted on `storage.googleapis.com/antigravity-public/antigravity-hub/`.
"""

from __future__ import annotations

from dataclasses import dataclass
import re
from typing import Dict
import urllib.request

GETTING_STARTED_MD_URL = "https://antigravity.google/docs/getting-started.md"

_TARBALL_RE = re.compile(
    r"https://storage\.googleapis\.com/antigravity-public/antigravity-hub/"
    r"(?P<version>[0-9A-Za-z.+_-]+)-(?P<build>\d{6,})/"
    r"(?P<platform>linux-x64|linux-arm)/Antigravity\.tar\.gz"
)

_PLATFORM_TO_ARCH = {
    "linux-x64": "x86_64",
    "linux-arm": "aarch64",
}


@dataclass(frozen=True)
class DocsReleaseDiscovery:
    """Release URLs extracted from `getting-started.md`."""

    version: str
    build_id: str
    tarball_urls: Dict[str, str]
    source_url: str


def parse_getting_started_md(
    markdown_text: str,
    source_url: str = GETTING_STARTED_MD_URL,
) -> DocsReleaseDiscovery:
    """Extract Antigravity App Linux `.tar.gz` URLs from official Getting Started Markdown."""
    discovered: Dict[str, tuple[str, str, str]] = {}

    for match in _TARBALL_RE.finditer(markdown_text):
        arch = _PLATFORM_TO_ARCH[match.group("platform")]
        url = match.group(0)
        version = match.group("version")
        build_id = match.group("build")
        if arch not in discovered:
            discovered[arch] = (version, build_id, url)

    if not discovered:
        raise ValueError(
            "No official Antigravity App Linux tarball URLs found in getting-started.md"
        )

    versions = {(v, b) for v, b, _ in discovered.values()}
    if len(versions) != 1:
        raise ValueError(
            f"Inconsistent Antigravity versions across architectures in docs: {versions}"
        )

    (version, build_id) = next(iter(versions))
    return DocsReleaseDiscovery(
        version=version,
        build_id=build_id,
        tarball_urls={arch: url for arch, (_, _, url) in discovered.items()},
        source_url=source_url,
    )


def fetch_docs_release(
    url: str = GETTING_STARTED_MD_URL,
    timeout: int = 20,
    user_agent: str = "linux-antigravity-release-checker/1.0",
) -> DocsReleaseDiscovery:
    """Fetch `getting-started.md` over HTTPS and extract official Linux download URLs."""
    if not url.startswith("https://"):
        raise ValueError(f"Refusing non-HTTPS documentation URL: {url!r}")
    req = urllib.request.Request(url, headers={"User-Agent": user_agent})
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        text = resp.read().decode("utf-8")
    return parse_getting_started_md(text, source_url=url)
