"""Primary upstream release detector using Google's official updater YAML manifest.

Inside Google's official Antigravity App Linux archive, `resources/app-update.yml`
declares:
    provider: generic
    url: https://antigravity-hub-auto-updater-974169037036.us-central1.run.app/manifest/

The Linux x64 channel manifest (`latest-x64-linux.yml`) returns structured YAML
containing the latest release version, exact GCS `<version>-<build_id>` path,
official AppImage URL, Base64 SHA-512 checksum, and byte size.
"""

from __future__ import annotations

from dataclasses import dataclass
import re
from typing import Optional
import urllib.request

MANIFEST_BASE_URL = (
    "https://antigravity-hub-auto-updater-974169037036.us-central1.run.app/manifest"
)
LINUX_X64_MANIFEST_URL = f"{MANIFEST_BASE_URL}/latest-x64-linux.yml"
GCS_HUB_PREFIX = "https://storage.googleapis.com/antigravity-public/antigravity-hub"

_GCS_PATH_RE = re.compile(
    r"^https://storage\.googleapis\.com/antigravity-public/antigravity-hub/"
    r"(?P<version>[0-9A-Za-z.+_-]+)-(?P<build>\d{6,})/"
    r"(?P<platform>linux-x64|linux-arm)/(?P<filename>[^\s]+)$"
)


@dataclass(frozen=True)
class UpdaterManifest:
    """Parsed fields from Google's electron-updater YAML manifest."""

    version: str
    build_id: str
    appimage_url: str
    appimage_sha512_b64: Optional[str]
    appimage_size: Optional[int]
    source_url: str

    def tarball_url(self, arch: str) -> str:
        """Construct the official GCS `.tar.gz` URL for `x86_64` or `aarch64`."""
        platform_dir = {"x86_64": "linux-x64", "aarch64": "linux-arm"}.get(arch)
        if not platform_dir:
            raise ValueError(f"Unsupported architecture: {arch!r}")
        return f"{GCS_HUB_PREFIX}/{self.version}-{self.build_id}/{platform_dir}/Antigravity.tar.gz"

    def appimage_url_for(self, arch: str) -> str:
        """Construct the official GCS `.AppImage` URL for `x86_64` or `aarch64`."""
        platform_dir = {"x86_64": "linux-x64", "aarch64": "linux-arm"}.get(arch)
        if not platform_dir:
            raise ValueError(f"Unsupported architecture: {arch!r}")
        return f"{GCS_HUB_PREFIX}/{self.version}-{self.build_id}/{platform_dir}/Antigravity.AppImage"


def parse_updater_yaml(yaml_text: str, source_url: str = LINUX_X64_MANIFEST_URL) -> UpdaterManifest:
    """Parse electron-updater YAML text using stdlib only (no PyYAML required)."""
    version: Optional[str] = None
    url: Optional[str] = None
    sha512: Optional[str] = None
    size: Optional[int] = None

    for raw_line in yaml_text.splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#"):
            continue
        if line.startswith("- "):
            line = line[2:].strip()

        if ":" not in line:
            continue
        key, val = line.split(":", 1)
        key = key.strip()
        val = val.strip().strip("'\"")

        if key == "version" and not version:
            version = val
        elif key == "url" and not url:
            url = val
        elif key == "sha512" and not sha512:
            sha512 = val
        elif key == "size" and size is None:
            try:
                size = int(val)
            except ValueError:
                pass

    if not version or not url:
        raise ValueError("Updater manifest is missing required 'version' or 'url' fields")

    match = _GCS_PATH_RE.match(url)
    if not match:
        raise ValueError(f"Updater manifest URL does not match official GCS pattern: {url!r}")

    url_version = match.group("version")
    build_id = match.group("build")
    if url_version != version:
        raise ValueError(
            f"Manifest version mismatch: header={version!r} vs url={url_version!r}"
        )

    return UpdaterManifest(
        version=version,
        build_id=build_id,
        appimage_url=url,
        appimage_sha512_b64=sha512,
        appimage_size=size,
        source_url=source_url,
    )


def fetch_updater_manifest(
    url: str = LINUX_X64_MANIFEST_URL,
    timeout: int = 20,
    user_agent: str = "linux-antigravity-release-checker/1.0",
) -> UpdaterManifest:
    """Fetch and parse Google's official Linux x64 updater YAML manifest over HTTPS."""
    if not url.startswith("https://"):
        raise ValueError(f"Refusing non-HTTPS manifest URL: {url!r}")
    req = urllib.request.Request(url, headers={"User-Agent": user_agent})
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        body = resp.read().decode("utf-8")
    return parse_updater_yaml(body, source_url=url)
