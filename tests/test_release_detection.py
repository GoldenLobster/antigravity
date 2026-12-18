"""Tests for multi-source Google Antigravity App release detection."""

from __future__ import annotations

import pytest

from scripts.upstream.docs_parser import parse_getting_started_md
from scripts.upstream.html_scraper import scrape_download_html
from scripts.upstream.manifest_client import parse_updater_yaml

SAMPLE_MANIFEST_YAML = """version: 2.42.0
files:
  - url: https://storage.googleapis.com/antigravity-public/antigravity-hub/2.42.0-6194469217894400/linux-x64/Antigravity.AppImage
    sha512: hzno2AjbcQ/SJzzoSiOoduB3/3UGoH/Bx/OhSweHr/EhsYTo4X5ezN40iUu1keGZHTFRNZmkz34cF3AMFrDaRg==
    size: 244057424
path: Antigravity.AppImage
sha512: hzno2AjbcQ/SJzzoSiOoduB3/3UGoH/Bx/OhSweHr/EhsYTo4X5ezN40iUu1keGZHTFRNZmkz34cF3AMFrDaRg==
"""

SAMPLE_GETTING_STARTED_MD = """
### Antigravity App

**Linux:**

[Download for x64](https://storage.googleapis.com/antigravity-public/antigravity-hub/2.42.0-6194469217894400/linux-x64/Antigravity.tar.gz)
[Download for ARM64](https://storage.googleapis.com/antigravity-public/antigravity-hub/2.42.0-6194469217894400/linux-arm/Antigravity.tar.gz)
"""

SAMPLE_DOWNLOAD_HTML = """
<html><body>
  <!-- Separate product: Antigravity IDE (must be ignored!) -->
  <a href="https://edgedl.me.gvt1.com/edgedl/release2/j0qc3/antigravity/stable/2.10.0-5643617398816768/linux-x64/Antigravity%20IDE.tar.gz">IDE</a>
  <!-- Legacy repos (must be ignored!) -->
  <code>https://us-central1-apt.pkg.dev/projects/antigravity-auto-updater-dev/</code>
  <!-- Current Antigravity App links -->
  <a href="https://storage.googleapis.com/antigravity-public/antigravity-hub/2.42.0-6194469217894400/linux-x64/Antigravity.tar.gz">Linux x64</a>
  <a href="https://storage.googleapis.com/antigravity-public/antigravity-hub/2.42.0-6194469217894400/linux-arm/Antigravity.tar.gz">Linux ARM64</a>
</body></html>
"""


def test_parse_official_updater_manifest() -> None:
    manifest = parse_updater_yaml(SAMPLE_MANIFEST_YAML)
    assert manifest.version == "2.42.0"
    assert manifest.build_id == "6194469217894400"
    assert manifest.appimage_size == 244057424
    assert manifest.tarball_url("x86_64").endswith(
        "/2.42.0-6194469217894400/linux-x64/Antigravity.tar.gz"
    )
    assert manifest.tarball_url("aarch64").endswith(
        "/2.42.0-6194469217894400/linux-arm/Antigravity.tar.gz"
    )


def test_manifest_rejects_untrusted_host() -> None:
    bad_yaml = """version: 2.42.0
files:
  - url: https://evil.example.com/2.42.0-6194469217894400/linux-x64/Antigravity.AppImage
"""
    with pytest.raises(ValueError, match="official GCS pattern"):
        parse_updater_yaml(bad_yaml)


def test_parse_getting_started_md() -> None:
    rel = parse_getting_started_md(SAMPLE_GETTING_STARTED_MD)
    assert rel.version == "2.42.0"
    assert rel.build_id == "6194469217894400"
    assert set(rel.tarball_urls.keys()) == {"x86_64", "aarch64"}


def test_html_scraper_ignores_ide_and_legacy_repos() -> None:
    scraped = scrape_download_html(SAMPLE_DOWNLOAD_HTML)
    assert scraped.version == "2.42.0"
    assert scraped.build_id == "6194469217894400"
    assert "edgedl.me.gvt1.com" not in scraped.tarball_urls["x86_64"]
    assert "antigravity-public/antigravity-hub" in scraped.tarball_urls["aarch64"]
