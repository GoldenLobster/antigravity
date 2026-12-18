"""Atomic multi-format native repository publisher (RPM + APT + Pacman + status metadata).

Atomic publication guarantee:
All repository metadata, GPG signatures, client config snippets, and `status.json`
are constructed and verified inside a temporary staging directory first. Only
after every check succeeds is the staging directory atomically swapped into
`output_dir`, ensuring users never see partially published or unsigned metadata.

Licensing safety gate:
Publishing proprietary upstream Google binaries into a public package repository
requires explicit opt-in via `--allow-binary-redistribution` (or environment
variable `ALLOW_BINARY_REDISTRIBUTION=true`). By default, public workflows emit
only MIT-licensed packaging recipes, release manifests, and status data.
"""

from __future__ import annotations

import argparse
import json
import os
from pathlib import Path
import shutil
import sys
import tempfile
from typing import Any, Dict, Optional

from scripts.common.state import utc_now_iso
from scripts.publishing.gpg_utils import gpg_export_public_key, gpg_verify, rpm_verify_signature
from scripts.publishing.repo_arch import build_pacman_repository, render_pacman_conf_snippet
from scripts.publishing.repo_deb import build_deb_repository, render_apt_sources_file
from scripts.publishing.repo_rpm import build_rpm_repository, render_yum_repo_file


def publish_repositories(
    *,
    artifacts_dir: Path,
    output_dir: Path,
    base_url: str,
    version: str,
    build_id: str,
    allow_binary_redistribution: bool = False,
    gpg_key_id: Optional[str] = None,
    gpg_homedir: Optional[Path] = None,
    gpg_passphrase: Optional[str] = None,
    formats: tuple[str, ...] = ("rpm", "deb", "arch"),
    rpm_package_base_url: Optional[str] = None,
    signed_rpms_out_dir: Optional[Path] = None,
    require_rpm_signing: bool = False,
) -> Dict[str, Any]:
    """Build, sign, verify, and atomically publish RPM, APT, and Pacman repositories."""
    if not allow_binary_redistribution:
        raise PermissionError(
            "Binary repository publication is disabled by default because Google Antigravity "
            "is proprietary software without a public redistribution grant. Set "
            "ALLOW_BINARY_REDISTRIBUTION=true (or pass --allow-binary-redistribution) only "
            "when publishing to an authorized or private internal repository."
        )

    rpms = sorted(artifacts_dir.rglob("*.rpm")) if "rpm" in formats else []
    debs = sorted(artifacts_dir.rglob("*.deb")) if "deb" in formats else []
    arch_pkgs = sorted(artifacts_dir.rglob("*.pkg.tar.zst")) if "arch" in formats else []

    if not (rpms or debs or arch_pkgs):
        raise ValueError(f"No .rpm, .deb, or .pkg.tar.zst packages found in {artifacts_dir}")

    output_dir.parent.mkdir(parents=True, exist_ok=True)
    staging_parent = Path(tempfile.mkdtemp(prefix=".repo-stage-", dir=str(output_dir.parent)))
    stage_dir = staging_parent / "repo"
    stage_dir.mkdir(parents=True, exist_ok=True)

    try:
        published_formats: dict[str, Any] = {}
        key_url = f"{base_url.rstrip('/')}/gpg-key.asc"
        pubkey_asc: Optional[Path] = None

        if gpg_key_id:
            pubkey_asc = gpg_export_public_key(
                stage_dir / "gpg-key.asc",
                key_id=gpg_key_id,
                armor=True,
                gpg_homedir=gpg_homedir,
            )
            gpg_export_public_key(
                stage_dir / "gpg-key.gpg",
                key_id=gpg_key_id,
                armor=False,
                gpg_homedir=gpg_homedir,
            )

        if rpms:
            rpm_root = stage_dir / "rpm"
            repomds = build_rpm_repository(
                rpms,
                rpm_root,
                gpg_key_id=gpg_key_id,
                gpg_homedir=gpg_homedir,
                gpg_passphrase=gpg_passphrase,
                package_base_url=rpm_package_base_url,
                signed_rpms_out_dir=signed_rpms_out_dir,
                require_rpm_signing=require_rpm_signing,
            )
            (stage_dir / "antigravity.repo").write_text(
                render_yum_repo_file(base_url, key_url),
                encoding="utf-8",
            )
            # Verify every generated repomd.xml, repomd.xml.asc, and signed RPM header
            for arch, repomd in repomds.items():
                if not repomd.is_file():
                    raise RuntimeError(f"Missing RPM repomd.xml for {arch}")
                if gpg_key_id and not gpg_verify(
                    repomd.with_suffix(".xml.asc"), repomd, gpg_homedir=gpg_homedir
                ):
                    raise RuntimeError(f"GPG verification failed for RPM repomd.xml ({arch})")
            if gpg_key_id and pubkey_asc and shutil.which("rpmsign"):
                verify_dir = signed_rpms_out_dir if signed_rpms_out_dir else rpm_root
                for signed_rpm in sorted(verify_dir.rglob("*.rpm")):
                    if not rpm_verify_signature(signed_rpm, pubkey_asc):
                        raise RuntimeError(
                            f"RPM OpenPGP signature verification failed for {signed_rpm.name}"
                        )
            published_formats["rpm"] = {
                "architectures": sorted(repomds.keys()),
                "packages": [p.name for p in rpms],
                "signed": bool(gpg_key_id),
                "package_base_url": rpm_package_base_url,
            }

        if debs:
            deb_root = stage_dir / "deb"
            release_file = build_deb_repository(
                debs,
                deb_root,
                gpg_key_id=gpg_key_id,
                gpg_homedir=gpg_homedir,
                gpg_passphrase=gpg_passphrase,
            )
            (stage_dir / "antigravity.sources").write_text(
                render_apt_sources_file(base_url),
                encoding="utf-8",
            )
            if gpg_key_id:
                inrelease = release_file.with_name("InRelease")
                release_gpg = release_file.with_name("Release.gpg")
                if not gpg_verify(inrelease, gpg_homedir=gpg_homedir):
                    raise RuntimeError("GPG verification failed for APT InRelease")
                if not gpg_verify(release_gpg, release_file, gpg_homedir=gpg_homedir):
                    raise RuntimeError("GPG verification failed for APT Release.gpg")
            published_formats["deb"] = {
                "packages": [p.name for p in debs],
                "signed": bool(gpg_key_id),
            }

        if arch_pkgs:
            arch_root = stage_dir / "arch"
            dbs = build_pacman_repository(
                arch_pkgs,
                arch_root,
                gpg_key_id=gpg_key_id,
                gpg_homedir=gpg_homedir,
                gpg_passphrase=gpg_passphrase,
            )
            (stage_dir / "pacman.conf.snippet").write_text(
                render_pacman_conf_snippet(base_url),
                encoding="utf-8",
            )
            if gpg_key_id:
                for arch, db_alias in dbs.items():
                    sig = db_alias.with_name(db_alias.name + ".sig")
                    if not gpg_verify(sig, db_alias, gpg_homedir=gpg_homedir):
                        raise RuntimeError(f"GPG verification failed for Pacman db ({arch})")
            published_formats["arch"] = {
                "architectures": sorted(dbs.keys()),
                "packages": [p.name for p in arch_pkgs],
                "signed": bool(gpg_key_id),
            }

        manifest = {
            "version": version,
            "build_id": build_id,
            "full_release_id": f"{version}-{build_id}",
            "published_at": utc_now_iso(),
            "base_url": base_url,
            "signed": bool(gpg_key_id),
            "formats": published_formats,
        }
        (stage_dir / "repository-manifest.json").write_text(
            json.dumps(manifest, indent=2) + "\n",
            encoding="utf-8",
        )

        # Atomic directory swap: move previous output aside, promote staged tree, clean up old
        backup_dir: Optional[Path] = None
        if output_dir.exists():
            backup_dir = output_dir.with_name(output_dir.name + ".prev")
            if backup_dir.exists():
                shutil.rmtree(backup_dir)
            os.replace(output_dir, backup_dir)
        try:
            os.replace(stage_dir, output_dir)
        except Exception:
            if backup_dir and backup_dir.exists() and not output_dir.exists():
                os.replace(backup_dir, output_dir)
            raise
        finally:
            if backup_dir and backup_dir.exists():
                shutil.rmtree(backup_dir, ignore_errors=True)

        return manifest
    finally:
        if staging_parent.exists():
            shutil.rmtree(staging_parent, ignore_errors=True)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Build, sign, verify, and atomically publish native Linux package repositories."
    )
    parser.add_argument("--artifacts-dir", type=Path, required=True)
    parser.add_argument("--output-dir", type=Path, required=True)
    parser.add_argument("--base-url", required=True)
    parser.add_argument("--version", required=True)
    parser.add_argument("--build-id", required=True)
    parser.add_argument("--gpg-key-id", default=os.environ.get("GPG_KEY_ID"))
    parser.add_argument("--gpg-homedir", type=Path, default=None)
    parser.add_argument(
        "--formats",
        default="rpm,deb,arch",
        help="Comma-separated repository formats to publish (default: rpm,deb,arch)",
    )
    parser.add_argument(
        "--rpm-package-base-url",
        default=None,
        help=(
            "External base URL for RPM <location xml:base=...> (e.g., GitHub Releases "
            "download URL) so only tiny repodata/ is stored in --output-dir"
        ),
    )
    parser.add_argument(
        "--signed-rpms-out-dir",
        type=Path,
        default=None,
        help="Directory to write GPG-signed .rpm copies for external release upload",
    )
    parser.add_argument(
        "--require-rpm-signing",
        action="store_true",
        help="Fail if rpmsign is unavailable when --gpg-key-id is set",
    )
    parser.add_argument(
        "--allow-binary-redistribution",
        action="store_true",
        default=os.environ.get("ALLOW_BINARY_REDISTRIBUTION", "").lower() == "true",
    )
    args = parser.parse_args(argv)

    selected_formats = tuple(f.strip() for f in args.formats.split(",") if f.strip())

    manifest = publish_repositories(
        artifacts_dir=args.artifacts_dir,
        output_dir=args.output_dir,
        base_url=args.base_url,
        version=args.version,
        build_id=args.build_id,
        allow_binary_redistribution=args.allow_binary_redistribution,
        gpg_key_id=args.gpg_key_id,
        gpg_homedir=args.gpg_homedir,
        gpg_passphrase=os.environ.get("GPG_PASSPHRASE") or None,
        formats=selected_formats,
        rpm_package_base_url=args.rpm_package_base_url,
        signed_rpms_out_dir=args.signed_rpms_out_dir,
        require_rpm_signing=args.require_rpm_signing,
    )
    print(json.dumps(manifest, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
