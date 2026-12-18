"""Zero-redistribution local native package builder & installer (`antigravity-pkg`).

Because Google Antigravity is proprietary software without a public binary
redistribution grant, this CLI lets any Linux user:
1. Detect the latest official Google Antigravity Linux release from Google's
   official endpoints.
2. Download the official `.tar.gz` directly from Google Cloud Storage
   (`https://storage.googleapis.com/antigravity-public/antigravity-hub/...`).
3. Verify HTTPS provenance, `Content-Length`, and GCS `CRC32C` integrity.
4. Build a native `.rpm`, `.deb`, `.pkg.tar.zst`, or `.AppImage` locally.
5. Install or upgrade it cleanly through the host's native package manager
   (`dnf`, `zypper`, `apt`, or `pacman`) without mirroring proprietary binaries.
"""

from __future__ import annotations

import argparse
from pathlib import Path
import platform
import shutil
import subprocess
import sys
import tempfile

from scripts.packaging.build_appimage import build_appimage
from scripts.packaging.build_arch import build_arch_package
from scripts.packaging.build_deb import build_deb
from scripts.packaging.build_rpm import build_rpm
from scripts.upstream.downloader import download_and_verify
from scripts.upstream.release_checker import detect_latest_release


def detect_host_arch() -> str:
    machine = platform.machine().lower()
    if machine in ("x86_64", "amd64"):
        return "x86_64"
    if machine in ("aarch64", "arm64"):
        return "aarch64"
    raise RuntimeError(f"Unsupported Linux CPU architecture: {machine!r}")


def detect_host_format() -> str:
    """Detect the preferred native package format on the current Linux system."""
    if shutil.which("dnf") or shutil.which("zypper") or shutil.which("rpm"):
        if Path("/etc/fedora-release").exists() or Path("/etc/redhat-release").exists() or Path("/etc/SuSE-release").exists():
            return "rpm"
    if shutil.which("apt-get") or shutil.which("dpkg"):
        if Path("/etc/debian_version").exists():
            return "deb"
    if shutil.which("pacman") or Path("/etc/arch-release").exists():
        return "arch"
    if shutil.which("rpmbuild"):
        return "rpm"
    if shutil.which("dpkg-deb"):
        return "deb"
    return "appimage"


def suggest_install_command(fmt: str, package_path: Path) -> list[str]:
    """Return the native package manager command to install the built package."""
    if fmt == "rpm":
        if shutil.which("dnf"):
            return ["sudo", "dnf", "install", "-y", str(package_path)]
        if shutil.which("zypper"):
            return ["sudo", "zypper", "install", "--allow-unsigned-rpm", str(package_path)]
        return ["sudo", "rpm", "-Uvh", str(package_path)]
    if fmt == "deb":
        return ["sudo", "apt", "install", "-y", str(package_path)]
    if fmt == "arch":
        return ["sudo", "pacman", "-U", "--noconfirm", str(package_path)]
    return [str(package_path)]


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="antigravity-pkg",
        description=(
            "Download official Google Antigravity directly from Google and build/install "
            "a native Linux package locally (zero third-party binary redistribution)."
        ),
    )
    parser.add_argument(
        "--format",
        choices=("auto", "rpm", "deb", "arch", "appimage"),
        default="auto",
        help="Target package format (default: auto-detect from host OS)",
    )
    parser.add_argument(
        "--arch",
        choices=("auto", "x86_64", "aarch64"),
        default="auto",
        help="Target CPU architecture (default: host architecture)",
    )
    parser.add_argument(
        "--output-dir",
        type=Path,
        default=Path("./dist"),
        help="Directory where the built native package will be saved",
    )
    parser.add_argument(
        "--tarball",
        type=Path,
        default=None,
        help="Use an already-downloaded official Antigravity.tar.gz instead of downloading",
    )
    parser.add_argument("--version", default=None, help="Override version when using --tarball")
    parser.add_argument("--build-id", default="0", help="Override build ID when using --tarball")
    parser.add_argument(
        "--install",
        action="store_true",
        help="Invoke the system package manager (with sudo) to install the built package",
    )
    args = parser.parse_args(argv)

    fmt = detect_host_format() if args.format == "auto" else args.format
    arch = detect_host_arch() if args.arch == "auto" else args.arch
    args.output_dir.mkdir(parents=True, exist_ok=True)

    with tempfile.TemporaryDirectory(prefix="linux-antigravity-local-") as tmp_str:
        tmp_dir = Path(tmp_str)
        tarball_path = args.tarball
        version = args.version
        build_id = args.build_id

        if tarball_path is None:
            print("Checking official Google Antigravity Linux release metadata...")
            detected = detect_latest_release(arches=(arch,), probe_head=True)
            version = detected["version"]
            build_id = detected["build_id"]
            tar_info = detected["artifacts"][arch]["tar_gz"]
            tarball_path = tmp_dir / f"Antigravity-{version}-{build_id}-{arch}.tar.gz"
            print(f"Downloading official Antigravity {version} ({arch}) from Google...")
            ver_res = download_and_verify(
                tar_info["url"],
                tarball_path,
                expected_size=tar_info.get("content_length"),
                expected_crc32c_b64=tar_info.get("crc32c_b64"),
            )
            print(
                f"Verified ({ver_res.upstream_auth_level}): "
                f"{ver_res.size_bytes} bytes, SHA-256={ver_res.sha256}"
            )

        print(f"Building native {fmt.upper()} package for {arch}...")
        if fmt == "rpm":
            pkg_path = build_rpm(
                output_dir=args.output_dir,
                arch=arch,
                version=version,
                build_id=build_id,
                tarball_path=tarball_path,
            )
        elif fmt == "deb":
            pkg_path = build_deb(
                output_dir=args.output_dir,
                arch=arch,
                version=version,
                build_id=build_id,
                tarball_path=tarball_path,
            )
        elif fmt == "arch":
            pkg_path = build_arch_package(
                output_dir=args.output_dir,
                arch=arch,
                version=version,
                build_id=build_id,
                tarball_path=tarball_path,
            )
        else:
            res = build_appimage(
                output_dir=args.output_dir,
                arch=arch,
                version=version,
                build_id=build_id,
                tarball_path=tarball_path,
            )
            pkg_path = res.artifact_path

        print(f"\nPackage built successfully: {pkg_path}")
        install_cmd = suggest_install_command(fmt, pkg_path)
        print(f"Install command: {' '.join(install_cmd)}")

        if args.install:
            if fmt == "appimage":
                print("AppImage is self-contained; run it directly or move it to ~/.local/bin.")
            else:
                subprocess.run(install_cmd, check=True)

    return 0


if __name__ == "__main__":
    sys.exit(main())
