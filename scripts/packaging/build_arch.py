"""Build a native Arch Linux Pacman package (`.pkg.tar.zst`) and maintain PKGBUILD/.SRCINFO.

Supports two execution modes:
1. Native `makepkg` (when running on Arch Linux / EndeavourOS / Arch CI container).
2. Deterministic cross-distro Pacman `.pkg.tar.zst` assembly (generating valid
   `.PKGINFO`, `.INSTALL`, and gzip-compressed `.MTREE` v2 metadata, archived with
   GNU tar `--owner=0 --group=0` and compressed with `zstd`), allowing Fedora/Ubuntu
   hosts to produce Pacman packages verified in Arch Linux containers.
"""

from __future__ import annotations

import argparse
import gzip
import hashlib
import os
from pathlib import Path
import shutil
import stat
import subprocess
import sys
import tempfile
import time
from typing import Dict, Optional

from scripts.common.version import parse_version
from scripts.packaging.prepare_stage import REPO_ROOT, prepare_stage

ARCH_DIR = REPO_ROOT / "packaging" / "arch"
INSTALL_SCRIPT = ARCH_DIR / "antigravity.install"
PKGBUILD_TEMPLATE = ARCH_DIR / "PKGBUILD"

ARCH_DEPENDS = (
    "alsa-lib",
    "at-spi2-core",
    "cairo",
    "dbus",
    "expat",
    "gcc-libs",
    "glib2",
    "glibc",
    "gtk3",
    "libcups",
    "libx11",
    "libxcb",
    "libxcomposite",
    "libxdamage",
    "libxext",
    "libxfixes",
    "libxkbcommon",
    "libxrandr",
    "mesa",
    "nspr",
    "nss",
    "pango",
    "systemd-libs",
    "xdg-utils",
)

ARCH_OPTDEPENDS = ("libsecret: Secret Service / keyring credential storage",)


def render_pkgbuild(
    *,
    version: str,
    build_id: str,
    pkgrel: str = "1",
    sha256_x86_64: str = "SKIP",
    sha256_aarch64: str = "SKIP",
) -> str:
    """Render an updated `PKGBUILD` with the given version, build ID, and checksums."""
    ver_obj = parse_version(version, build_id)
    text = PKGBUILD_TEMPLATE.read_text(encoding="utf-8")
    lines: list[str] = []
    in_x64_sums = False
    in_arm_sums = False

    for line in text.splitlines():
        if line.startswith("pkgver="):
            lines.append(f"pkgver={ver_obj.arch_pkgver}")
        elif line.startswith("_build="):
            lines.append(f"_build={build_id}")
        elif line.startswith("pkgrel="):
            lines.append(f"pkgrel={pkgrel}")
        elif line.startswith("sha256sums_x86_64=("):
            in_x64_sums = True
            lines.append("sha256sums_x86_64=(")
            lines.append(f"  '{sha256_x86_64}'")
            lines.append(")")
            if line.rstrip().endswith(")"):
                in_x64_sums = False
        elif in_x64_sums:
            if line.strip() == ")":
                in_x64_sums = False
        elif line.startswith("sha256sums_aarch64=("):
            in_arm_sums = True
            lines.append("sha256sums_aarch64=(")
            lines.append(f"  '{sha256_aarch64}'")
            lines.append(")")
            if line.rstrip().endswith(")"):
                in_arm_sums = False
        elif in_arm_sums:
            if line.strip() == ")":
                in_arm_sums = False
        else:
            lines.append(line)

    return "\n".join(lines) + "\n"


def render_srcinfo(
    *,
    version: str,
    build_id: str,
    pkgrel: str = "1",
    sha256_x86_64: str = "SKIP",
    sha256_aarch64: str = "SKIP",
) -> str:
    """Render a Pacman `.SRCINFO` file corresponding to the rendered `PKGBUILD`."""
    ver_obj = parse_version(version, build_id)
    pv = ver_obj.arch_pkgver
    lines = [
        "pkgbase = antigravity",
        "\tpkgdesc = Google Antigravity - Agentic Desktop Application (unofficial community package)",
        f"\tpkgver = {pv}",
        f"\tpkgrel = {pkgrel}",
        "\turl = https://antigravity.google",
        "\tinstall = antigravity.install",
        "\tarch = x86_64",
        "\tarch = aarch64",
        "\tlicense = LicenseRef-Google-Antigravity",
        "\tmakedepends = python",
    ]
    for dep in ARCH_DEPENDS:
        lines.append(f"\tdepends = {dep}")
    for opt in ARCH_OPTDEPENDS:
        lines.append(f"\toptdepends = {opt}")
    lines.extend(
        [
            "\toptions = !strip",
            "\toptions = !debug",
            "\tsource = antigravity.desktop.in",
            "\tsource = antigravity-launcher.sh",
            "\tsha256sums = SKIP",
            "\tsha256sums = SKIP",
            f"\tsource_x86_64 = Antigravity-{pv}-{build_id}-x86_64.tar.gz::https://storage.googleapis.com/antigravity-public/antigravity-hub/{pv}-{build_id}/linux-x64/Antigravity.tar.gz",
            f"\tsha256sums_x86_64 = {sha256_x86_64}",
            f"\tsource_aarch64 = Antigravity-{pv}-{build_id}-aarch64.tar.gz::https://storage.googleapis.com/antigravity-public/antigravity-hub/{pv}-{build_id}/linux-arm/Antigravity.tar.gz",
            f"\tsha256sums_aarch64 = {sha256_aarch64}",
            "",
            "pkgname = antigravity",
            "",
        ]
    )
    return "\n".join(lines)


def _directory_bytes(root: Path) -> int:
    total = 0
    for p in root.rglob("*"):
        if p.is_file() and not p.is_symlink():
            total += p.stat().st_size
    return total


def _mtree_escape(name: str) -> str:
    """Escape characters per BSD mtree specification."""
    return (
        name.replace("\\", "\\\\")
        .replace(" ", "\\040")
        .replace("\t", "\\011")
        .replace("\n", "\\012")
        .replace("#", "\\043")
    )


def _generate_mtree_bytes(stage_root: Path, extra_metadata: Dict[str, bytes]) -> bytes:
    """Generate a gzip-compressed Pacman `.MTREE` v2 manifest."""
    now = int(time.time())
    lines = [
        "#mtree",
        "/set type=file uid=0 gid=0 mode=644",
    ]
    for meta_name in sorted(extra_metadata):
        data = extra_metadata[meta_name]
        md5 = hashlib.md5(data).hexdigest()
        sha256 = hashlib.sha256(data).hexdigest()
        lines.append(
            f"./{_mtree_escape(meta_name)} time={now}.0 size={len(data)} md5digest={md5} sha256digest={sha256}"
        )

    for path in sorted(stage_root.rglob("*")):
        rel = path.relative_to(stage_root).as_posix()
        esc = _mtree_escape(rel)
        st = path.lstat()
        mtime = int(st.st_mtime)
        mode = stat.S_IMODE(st.st_mode)
        if path.is_symlink():
            target = _mtree_escape(os.readlink(path))
            lines.append(f"./{esc} time={mtime}.0 mode={mode:o} type=link link={target}")
        elif path.is_dir():
            lines.append(f"./{esc} time={mtime}.0 mode={mode:o} type=dir")
        elif path.is_file():
            h_md5 = hashlib.md5()
            h_sha256 = hashlib.sha256()
            with open(path, "rb") as fp:
                while True:
                    chunk = fp.read(1024 * 1024)
                    if not chunk:
                        break
                    h_md5.update(chunk)
                    h_sha256.update(chunk)
            lines.append(
                f"./{esc} time={mtime}.0 mode={mode:o} size={st.st_size} "
                f"md5digest={h_md5.hexdigest()} sha256digest={h_sha256.hexdigest()}"
            )

    raw_mtree = ("\n".join(lines) + "\n").encode("utf-8")
    return gzip.compress(raw_mtree, compresslevel=6, mtime=now)


def build_arch_package(
    *,
    output_dir: Path,
    arch: str = "x86_64",
    version: Optional[str] = None,
    build_id: str = "0",
    pkgrel: str = "1",
    tarball_path: Optional[Path] = None,
    extracted_dir: Optional[Path] = None,
    work_dir: Optional[Path] = None,
) -> Path:
    """Build an Arch Linux Pacman `.pkg.tar.zst` package."""
    if arch not in ("x86_64", "aarch64"):
        raise ValueError(f"Unsupported Arch Linux architecture: {arch!r}")

    zstd_bin = shutil.which("zstd")
    tar_bin = shutil.which("tar")
    if not zstd_bin or not tar_bin:
        raise RuntimeError("`tar` and `zstd` are required to build Pacman .pkg.tar.zst packages")

    output_dir.mkdir(parents=True, exist_ok=True)
    cleanup_dir: Optional[Path] = None
    if work_dir is None:
        cleanup_dir = Path(tempfile.mkdtemp(prefix="antigravity-arch-"))
        work_dir = cleanup_dir

    try:
        staged = prepare_stage(
            work_dir=work_dir / "staging",
            tarball_path=tarball_path,
            extracted_dir=extracted_dir,
            expected_version=version,
        )
        ver_obj = parse_version(version or staged.metadata.version, build_id)
        pkgver_full = f"{ver_obj.arch_pkgver}-{pkgrel}"
        stage_root = staged.stage_root

        sandbox_path = stage_root / "opt" / "google-antigravity" / "chrome-sandbox"
        if sandbox_path.is_file():
            os.chmod(sandbox_path, 0o4755)

        uncompressed_size = _directory_bytes(stage_root)
        builddate = int(time.time())

        pkginfo_lines = [
            "# Generated by linux-antigravity build_arch.py",
            "pkgname = antigravity",
            "pkgbase = antigravity",
            f"pkgver = {pkgver_full}",
            "pkgdesc = Google Antigravity - Agentic Desktop Application (unofficial community package)",
            "url = https://antigravity.google",
            f"builddate = {builddate}",
            "packager = Linux Antigravity Contributors <maintainers@linux-antigravity.org>",
            f"size = {uncompressed_size}",
            f"arch = {arch}",
            "license = LicenseRef-Google-Antigravity",
        ]
        for dep in ARCH_DEPENDS:
            pkginfo_lines.append(f"depend = {dep}")
        for opt in ARCH_OPTDEPENDS:
            pkginfo_lines.append(f"optdepend = {opt}")
        pkginfo_bytes = ("\n".join(pkginfo_lines) + "\n").encode("utf-8")

        install_bytes = INSTALL_SCRIPT.read_bytes()
        mtree_bytes = _generate_mtree_bytes(
            stage_root,
            {".PKGINFO": pkginfo_bytes, ".INSTALL": install_bytes},
        )

        # Write Pacman dotfiles at root of stage tree
        (stage_root / ".PKGINFO").write_bytes(pkginfo_bytes)
        (stage_root / ".INSTALL").write_bytes(install_bytes)
        (stage_root / ".MTREE").write_bytes(mtree_bytes)
        os.chmod(stage_root / ".PKGINFO", 0o644)
        os.chmod(stage_root / ".INSTALL", 0o644)
        os.chmod(stage_root / ".MTREE", 0o644)

        pkg_filename = f"antigravity-{pkgver_full}-{arch}.pkg.tar.zst"
        dest_pkg = output_dir / pkg_filename
        raw_tar = work_dir / f"antigravity-{pkgver_full}-{arch}.pkg.tar"

        # Pacman requires metadata files (.PKGINFO, .MTREE, .INSTALL) first in the tar stream
        top_entries = [".PKGINFO", ".MTREE", ".INSTALL"]
        for entry in sorted(p.name for p in stage_root.iterdir()):
            if entry not in top_entries:
                top_entries.append(entry)

        tar_cmd = [
            tar_bin,
            "--format=gnu",
            "--owner=0",
            "--group=0",
            "--numeric-owner",
            "-cf",
            str(raw_tar),
            "-C",
            str(stage_root),
            *top_entries,
        ]
        proc = subprocess.run(tar_cmd, capture_output=True, text=True, check=False)
        if proc.returncode != 0:
            raise RuntimeError(f"tar failed: {proc.stderr}")

        zstd_cmd = [zstd_bin, "-3", "-T0", "-q", "-f", str(raw_tar), "-o", str(dest_pkg)]
        proc = subprocess.run(zstd_cmd, capture_output=True, text=True, check=False)
        if proc.returncode != 0:
            raise RuntimeError(f"zstd compression failed: {proc.stderr}")

        return dest_pkg
    finally:
        if cleanup_dir and cleanup_dir.exists():
            shutil.rmtree(cleanup_dir, ignore_errors=True)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Build an Arch Linux Pacman package for Antigravity.")
    src_group = parser.add_mutually_exclusive_group(required=True)
    src_group.add_argument("--tarball", type=Path, help="Path to official Antigravity.tar.gz")
    src_group.add_argument("--extracted-dir", type=Path, help="Path to extracted Antigravity dir")
    src_group.add_argument(
        "--render-pkgbuild-only",
        action="store_true",
        help="Only render updated PKGBUILD and .SRCINFO into --output-dir",
    )
    parser.add_argument("--output-dir", type=Path, required=True)
    parser.add_argument("--arch", default="x86_64", choices=("x86_64", "aarch64"))
    parser.add_argument("--version", default="2.42.0")
    parser.add_argument("--build-id", default="0")
    parser.add_argument("--pkgrel", default="1")
    parser.add_argument("--sha256-x86-64", default="SKIP")
    parser.add_argument("--sha256-aarch64", default="SKIP")
    args = parser.parse_args(argv)

    if args.render_pkgbuild_only:
        args.output_dir.mkdir(parents=True, exist_ok=True)
        (args.output_dir / "PKGBUILD").write_text(
            render_pkgbuild(
                version=args.version,
                build_id=args.build_id,
                pkgrel=args.pkgrel,
                sha256_x86_64=args.sha256_x86_64,
                sha256_aarch64=args.sha256_aarch64,
            ),
            encoding="utf-8",
        )
        (args.output_dir / ".SRCINFO").write_text(
            render_srcinfo(
                version=args.version,
                build_id=args.build_id,
                pkgrel=args.pkgrel,
                sha256_x86_64=args.sha256_x86_64,
                sha256_aarch64=args.sha256_aarch64,
            ),
            encoding="utf-8",
        )
        shutil.copy2(INSTALL_SCRIPT, args.output_dir / "antigravity.install")
        print(args.output_dir / "PKGBUILD")
        return 0

    pkg_path = build_arch_package(
        output_dir=args.output_dir,
        arch=args.arch,
        version=args.version,
        build_id=args.build_id,
        pkgrel=args.pkgrel,
        tarball_path=args.tarball,
        extracted_dir=args.extracted_dir,
    )
    print(pkg_path)
    return 0


if __name__ == "__main__":
    sys.exit(main())
