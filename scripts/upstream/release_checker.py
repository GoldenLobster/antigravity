"""Multi-source Google Antigravity App Linux release detector.

Detection priority:
1. Primary structured API: Google's official electron-updater YAML manifest
   (`https://antigravity-hub-auto-updater-974169037036.us-central1.run.app/manifest/latest-x64-linux.yml`).
2. Secondary structured docs: Google's official Getting Started Markdown
   (`https://antigravity.google/docs/getting-started.md`).
3. Isolated fallback HTML scraper: `https://antigravity.google/download`.

Every discovered archive URL is verified via an HTTPS `HEAD` request against
`storage.googleapis.com/antigravity-public/antigravity-hub/` to confirm HTTP 200,
architecture availability (`x86_64`, `aarch64`), exact `Content-Length`, `ETag`,
`Last-Modified`, and `x-goog-hash` (`crc32c`).
"""

from __future__ import annotations

import argparse
from dataclasses import dataclass, asdict
import json
from pathlib import Path
import sys
from typing import Any, Dict, List, Optional
import urllib.error
import urllib.request

from scripts.common.state import load_state, record_check_result, save_state, utc_now_iso
from scripts.common.version import compare_versions, is_newer_release
from scripts.upstream.docs_parser import fetch_docs_release
from scripts.upstream.html_scraper import fetch_scraped_release
from scripts.upstream.manifest_client import UpdaterManifest, fetch_updater_manifest
from scripts.upstream.verifier import parse_x_goog_hash, validate_official_archive_url

SUPPORTED_ARCHES = ("x86_64", "aarch64")
DEFAULT_USER_AGENT = "linux-antigravity-release-checker/1.0"


@dataclass(frozen=True)
class RemoteArtifactMetadata:
    """Verified HEAD metadata for an official Google GCS artifact."""

    arch: str
    format: str
    url: str
    available: bool
    content_length: Optional[int] = None
    etag: Optional[str] = None
    last_modified: Optional[str] = None
    crc32c_b64: Optional[str] = None
    manifest_sha512_b64: Optional[str] = None
    http_status: Optional[int] = None
    error: Optional[str] = None


def probe_artifact_head(
    arch: str,
    fmt: str,
    url: str,
    *,
    manifest_sha512_b64: Optional[str] = None,
    timeout: int = 20,
) -> RemoteArtifactMetadata:
    """Issue an HTTPS HEAD request to verify archive existence and capture GCS metadata."""
    validate_official_archive_url(url)
    req = urllib.request.Request(url, headers={"User-Agent": DEFAULT_USER_AGENT}, method="HEAD")
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            validate_official_archive_url(resp.geturl())
            cl = resp.headers.get("Content-Length")
            goog_hashes = parse_x_goog_hash(resp.headers.get_all("x-goog-hash"))
            return RemoteArtifactMetadata(
                arch=arch,
                format=fmt,
                url=url,
                available=resp.status == 200,
                content_length=int(cl) if (cl and cl.isdigit()) else None,
                etag=resp.headers.get("ETag"),
                last_modified=resp.headers.get("Last-Modified"),
                crc32c_b64=goog_hashes.get("crc32c"),
                manifest_sha512_b64=manifest_sha512_b64,
                http_status=resp.status,
            )
    except urllib.error.HTTPError as exc:
        return RemoteArtifactMetadata(
            arch=arch,
            format=fmt,
            url=url,
            available=False,
            http_status=exc.code,
            error=str(exc),
        )
    except Exception as exc:
        return RemoteArtifactMetadata(
            arch=arch,
            format=fmt,
            url=url,
            available=False,
            error=str(exc),
        )


def detect_latest_release(
    *,
    arches: tuple[str, ...] = SUPPORTED_ARCHES,
    probe_head: bool = True,
    timeout: int = 20,
) -> Dict[str, Any]:
    """Query official upstream sources and return a structured release discovery record."""
    sources_checked: List[Dict[str, Any]] = []
    manifest: Optional[UpdaterManifest] = None
    version: Optional[str] = None
    build_id: Optional[str] = None
    tarball_urls: Dict[str, str] = {}
    appimage_urls: Dict[str, str] = {}
    primary_source = ""

    # 1. Primary structured YAML manifest
    try:
        manifest = fetch_updater_manifest(timeout=timeout)
        version = manifest.version
        build_id = manifest.build_id
        primary_source = "official_updater_manifest"
        for arch in arches:
            tarball_urls[arch] = manifest.tarball_url(arch)
            appimage_urls[arch] = manifest.appimage_url_for(arch)
        sources_checked.append(
            {
                "source": "official_updater_manifest",
                "url": manifest.source_url,
                "status": "ok",
                "version": manifest.version,
                "build_id": manifest.build_id,
            }
        )
    except Exception as exc:
        sources_checked.append(
            {"source": "official_updater_manifest", "status": "error", "error": str(exc)}
        )

    # 2. Secondary structured Markdown docs (cross-check or primary fallback)
    try:
        docs_rel = fetch_docs_release(timeout=timeout)
        sources_checked.append(
            {
                "source": "official_getting_started_md",
                "url": docs_rel.source_url,
                "status": "ok",
                "version": docs_rel.version,
                "build_id": docs_rel.build_id,
            }
        )
        if version is None or compare_versions(
            docs_rel.version, version, docs_rel.build_id, build_id
        ) > 0:
            version = docs_rel.version
            build_id = docs_rel.build_id
            primary_source = "official_getting_started_md"
            tarball_urls = dict(docs_rel.tarball_urls)
        else:
            # Fill any missing arch URLs from docs if versions match
            if docs_rel.version == version and docs_rel.build_id == build_id:
                for arch, url in docs_rel.tarball_urls.items():
                    tarball_urls.setdefault(arch, url)
    except Exception as exc:
        sources_checked.append(
            {"source": "official_getting_started_md", "status": "error", "error": str(exc)}
        )

    # 3. Isolated fallback HTML scraper (only used if both structured sources failed)
    if version is None or not tarball_urls:
        try:
            scraped = fetch_scraped_release(timeout=timeout)
            version = scraped.version
            build_id = scraped.build_id
            primary_source = "official_download_html_fallback"
            tarball_urls = dict(scraped.tarball_urls)
            sources_checked.append(
                {
                    "source": "official_download_html_fallback",
                    "url": scraped.source_url,
                    "status": "ok",
                    "version": scraped.version,
                    "build_id": scraped.build_id,
                }
            )
        except Exception as exc:
            sources_checked.append(
                {
                    "source": "official_download_html_fallback",
                    "status": "error",
                    "error": str(exc),
                }
            )

    if not version or not build_id or not tarball_urls:
        raise RuntimeError(
            f"Unable to detect upstream Antigravity release from any source: {sources_checked}"
        )

    artifacts: Dict[str, Dict[str, Any]] = {}
    available_arches: List[str] = []

    for arch in arches:
        tar_url = tarball_urls.get(arch)
        if not tar_url:
            continue
        if probe_head:
            tar_meta = probe_artifact_head(arch, "tar.gz", tar_url, timeout=timeout)
            appimg_url = appimage_urls.get(arch)
            appimg_meta: Optional[RemoteArtifactMetadata] = None
            if appimg_url:
                sha512_b64 = (
                    manifest.appimage_sha512_b64
                    if (manifest and arch == "x86_64" and manifest.version == version)
                    else None
                )
                appimg_meta = probe_artifact_head(
                    arch, "AppImage", appimg_url, manifest_sha512_b64=sha512_b64, timeout=timeout
                )
            if tar_meta.available:
                available_arches.append(arch)
            artifacts[arch] = {
                "tar_gz": asdict(tar_meta),
                "appimage": asdict(appimg_meta) if appimg_meta else None,
            }
        else:
            available_arches.append(arch)
            artifacts[arch] = {
                "tar_gz": {
                    "arch": arch,
                    "format": "tar.gz",
                    "url": tar_url,
                    "available": True,
                },
                "appimage": (
                    {
                        "arch": arch,
                        "format": "AppImage",
                        "url": appimage_urls[arch],
                        "available": True,
                        "manifest_sha512_b64": (
                            manifest.appimage_sha512_b64
                            if (manifest and arch == "x86_64" and manifest.version == version)
                            else None
                        ),
                    }
                    if arch in appimage_urls
                    else None
                ),
            }

    if not available_arches:
        raise RuntimeError(
            f"Detected Antigravity {version}-{build_id}, but no Linux archives passed HEAD verification"
        )

    return {
        "version": version,
        "build_id": build_id,
        "full_release_id": f"{version}-{build_id}",
        "detected_at": utc_now_iso(),
        "primary_source": primary_source,
        "sources_checked": sources_checked,
        "architectures": available_arches,
        "artifacts": artifacts,
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Check Google's official Antigravity App Linux release channels."
    )
    parser.add_argument(
        "--state-file",
        type=Path,
        default=Path("data/releases.json"),
        help="Path to machine-readable releases.json state file",
    )
    parser.add_argument(
        "--output-json",
        type=Path,
        default=None,
        help="Optional path to write detected release JSON",
    )
    parser.add_argument(
        "--github-output",
        type=Path,
        default=None,
        help="Optional path to GitHub Actions $GITHUB_OUTPUT file",
    )
    parser.add_argument(
        "--update-check-timestamp",
        action="store_true",
        help="Update last_checked_at in state-file without changing current_release",
    )
    parser.add_argument("--no-head-probe", action="store_true")
    args = parser.parse_args(argv)

    state = load_state(args.state_file)
    current = state.get("current_release") or {}
    current_version = current.get("version")
    current_build = current.get("build_id")

    detected = detect_latest_release(probe_head=not args.no_head_probe)
    update_available = is_newer_release(
        detected["version"],
        detected["build_id"],
        current_version,
        current_build,
    )
    detected["update_available"] = update_available
    detected["current_published_version"] = current_version
    detected["current_published_build_id"] = current_build

    if args.update_check_timestamp:
        updated = record_check_result(
            state,
            status="update_available" if update_available else "up_to_date",
        )
        save_state(updated, args.state_file)

    if args.output_json:
        args.output_json.parent.mkdir(parents=True, exist_ok=True)
        args.output_json.write_text(json.dumps(detected, indent=2) + "\n", encoding="utf-8")

    if args.github_output:
        with open(args.github_output, "a", encoding="utf-8") as gh_out:
            gh_out.write(f"update_available={'true' if update_available else 'false'}\n")
            gh_out.write(f"version={detected['version']}\n")
            gh_out.write(f"build_id={detected['build_id']}\n")
            gh_out.write(f"full_release_id={detected['full_release_id']}\n")
            gh_out.write(f"architectures={','.join(detected['architectures'])}\n")

    print(json.dumps(detected, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
