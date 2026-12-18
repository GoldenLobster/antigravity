"""Open Build Service (OBS) source preparation and sync helper.

Important licensing note:
The public openSUSE Build Service instance (`build.opensuse.org`) restricts
hosting proprietary software without explicit redistribution rights. This helper
is designed for authorized or private self-hosted OBS instances and requires
explicit opt-in (`--allow-binary-redistribution` or
`ALLOW_BINARY_REDISTRIBUTION=true`) before uploading proprietary upstream
archives.
"""

from __future__ import annotations

import argparse
import os
from pathlib import Path
import shutil
import subprocess
import sys

from scripts.packaging.build_arch import render_pkgbuild
from scripts.packaging.prepare_stage import REPO_ROOT


def prepare_obs_package_dir(
    dest_dir: Path,
    *,
    version: str,
    build_id: str,
    release: str = "1",
    sha256_x86_64: str = "SKIP",
    sha256_aarch64: str = "SKIP",
    staged_tarball: Path | None = None,
) -> Path:
    """Populate a directory with OBS-ready RPM spec, Debian metadata, PKGBUILD, and `_service`."""
    dest_dir.mkdir(parents=True, exist_ok=True)
    shutil.copy2(REPO_ROOT / "packaging" / "rpm" / "antigravity.spec", dest_dir / "antigravity.spec")
    shutil.copy2(REPO_ROOT / "packaging" / "obs" / "_service", dest_dir / "_service")
    shutil.copy2(REPO_ROOT / "packaging" / "arch" / "antigravity.install", dest_dir / "antigravity.install")
    shutil.copy2(REPO_ROOT / "packaging" / "common" / "antigravity.desktop.in", dest_dir / "antigravity.desktop.in")
    shutil.copy2(REPO_ROOT / "packaging" / "common" / "antigravity-launcher.sh", dest_dir / "antigravity-launcher.sh")

    (dest_dir / "PKGBUILD").write_text(
        render_pkgbuild(
            version=version,
            build_id=build_id,
            pkgrel=release,
            sha256_x86_64=sha256_x86_64,
            sha256_aarch64=sha256_aarch64,
        ),
        encoding="utf-8",
    )

    if staged_tarball is not None:
        shutil.copy2(staged_tarball, dest_dir / "antigravity-staged.tar.gz")

    return dest_dir


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Prepare or sync an Open Build Service package.")
    parser.add_argument("--output-dir", type=Path, required=True)
    parser.add_argument("--version", required=True)
    parser.add_argument("--build-id", required=True)
    parser.add_argument("--release", default="1")
    parser.add_argument("--staged-tarball", type=Path, default=None)
    parser.add_argument("--push", action="store_true", help="Commit to configured OBS instance via `osc`")
    parser.add_argument(
        "--allow-binary-redistribution",
        action="store_true",
        default=os.environ.get("ALLOW_BINARY_REDISTRIBUTION", "").lower() == "true",
    )
    args = parser.parse_args(argv)

    if args.staged_tarball and not args.allow_binary_redistribution:
        print(
            "Refusing to bundle proprietary upstream archive for OBS without "
            "--allow-binary-redistribution / ALLOW_BINARY_REDISTRIBUTION=true.",
            file=sys.stderr,
        )
        return 2

    pkg_dir = prepare_obs_package_dir(
        args.output_dir,
        version=args.version,
        build_id=args.build_id,
        release=args.release,
        staged_tarball=args.staged_tarball,
    )
    print(f"Prepared OBS sources in {pkg_dir}")

    if args.push:
        osc = shutil.which("osc")
        if not osc:
            print("`osc` CLI not installed; cannot push to OBS.", file=sys.stderr)
            return 1
        api_url = os.environ.get("OBS_API_URL")
        if not api_url:
            print("OBS_API_URL environment variable must be set to push to OBS.", file=sys.stderr)
            return 1
        subprocess.run([osc, "-A", api_url, "addremove"], cwd=pkg_dir, check=True)
        subprocess.run(
            [osc, "-A", api_url, "commit", "-m", f"Update antigravity to {args.version}-{args.build_id}"],
            cwd=pkg_dir,
            check=True,
        )
    return 0


if __name__ == "__main__":
    sys.exit(main())
