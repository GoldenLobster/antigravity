"""Build a native DEB package for Debian, Ubuntu, Linux Mint, and Pop!_OS."""

from __future__ import annotations

import argparse
import hashlib
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
from typing import Optional

from scripts.common.version import parse_version
from scripts.packaging.prepare_stage import REPO_ROOT, prepare_stage

DEB_TEMPLATE_DIR = REPO_ROOT / "packaging" / "deb" / "debian"
ARCH_TO_DEB = {
    "x86_64": "amd64",
    "amd64": "amd64",
    "aarch64": "arm64",
    "arm64": "arm64",
}


def _directory_size_kb(root: Path) -> int:
    total = 0
    for path in root.rglob("*"):
        if path.is_file() and not path.is_symlink():
            total += path.stat().st_size
    return max(1, (total + 1023) // 1024)


def _generate_md5sums(pkg_root: Path) -> str:
    lines: list[str] = []
    for path in sorted(pkg_root.rglob("*")):
        if not path.is_file() or path.is_symlink():
            continue
        rel = path.relative_to(pkg_root).as_posix()
        if rel.startswith("DEBIAN/"):
            continue
        h = hashlib.md5()
        with open(path, "rb") as fp:
            while True:
                chunk = fp.read(1024 * 1024)
                if not chunk:
                    break
                h.update(chunk)
        lines.append(f"{h.hexdigest()}  {rel}")
    return "\n".join(lines) + "\n"


def build_deb(
    *,
    output_dir: Path,
    arch: str = "x86_64",
    version: Optional[str] = None,
    build_id: str = "0",
    release: str = "1",
    tarball_path: Optional[Path] = None,
    extracted_dir: Optional[Path] = None,
    work_dir: Optional[Path] = None,
) -> Path:
    """Build a `.deb` package using `dpkg-deb` and return its path."""
    dpkg_deb = shutil.which("dpkg-deb")
    if not dpkg_deb:
        raise RuntimeError("`dpkg-deb` not found in PATH; install dpkg to build DEB packages")

    deb_arch = ARCH_TO_DEB.get(arch)
    if not deb_arch:
        raise ValueError(f"Unsupported DEB architecture: {arch!r}")

    output_dir.mkdir(parents=True, exist_ok=True)
    cleanup_dir: Optional[Path] = None
    if work_dir is None:
        cleanup_dir = Path(tempfile.mkdtemp(prefix="antigravity-deb-"))
        work_dir = cleanup_dir

    try:
        staged = prepare_stage(
            work_dir=work_dir / "staging",
            tarball_path=tarball_path,
            extracted_dir=extracted_dir,
            expected_version=version,
        )
        ver_obj = parse_version(version or staged.metadata.version, build_id)
        deb_version = f"{ver_obj.deb_version}-{release}"

        pkg_root = staged.stage_root

        # Debian copyright location
        doc_dir = pkg_root / "usr" / "share" / "doc" / "antigravity"
        doc_dir.mkdir(parents=True, exist_ok=True)
        shutil.copy2(DEB_TEMPLATE_DIR / "copyright", doc_dir / "copyright")
        os.chmod(doc_dir / "copyright", 0o644)

        # Ensure chrome-sandbox mode 4755 inside package archive
        sandbox_path = pkg_root / "opt" / "google-antigravity" / "chrome-sandbox"
        if sandbox_path.is_file():
            os.chmod(sandbox_path, 0o4755)

        installed_kb = _directory_size_kb(pkg_root)

        debian_dir = pkg_root / "DEBIAN"
        debian_dir.mkdir(parents=True, exist_ok=True)
        os.chmod(pkg_root, 0o755)
        os.chmod(debian_dir, 0o755)

        control_tpl = (DEB_TEMPLATE_DIR / "control.in").read_text(encoding="utf-8")
        control_text = (
            control_tpl.replace("@DEB_VERSION@", deb_version)
            .replace("@DEB_ARCH@", deb_arch)
            .replace("@INSTALLED_SIZE_KB@", str(installed_kb))
            .replace("@UPSTREAM_RELEASE_ID@", ver_obj.full_release_id)
        )
        (debian_dir / "control").write_text(control_text, encoding="utf-8")
        os.chmod(debian_dir / "control", 0o644)

        for script_name in ("postinst", "postrm"):
            dst = debian_dir / script_name
            shutil.copy2(DEB_TEMPLATE_DIR / script_name, dst)
            os.chmod(dst, 0o755)

        (debian_dir / "md5sums").write_text(_generate_md5sums(pkg_root), encoding="utf-8")
        os.chmod(debian_dir / "md5sums", 0o644)

        deb_name = f"antigravity_{deb_version}_{deb_arch}.deb"
        dest_deb = output_dir / deb_name

        cmd = [
            dpkg_deb,
            "--root-owner-group",
            "-Zxz",
            "-z1",
            "--build",
            str(pkg_root),
            str(dest_deb),
        ]
        proc = subprocess.run(cmd, capture_output=True, text=True, check=False)
        if proc.returncode != 0:
            raise RuntimeError(
                f"dpkg-deb failed (exit {proc.returncode}):\nSTDOUT:\n{proc.stdout}\nSTDERR:\n{proc.stderr}"
            )

        return dest_deb
    finally:
        if cleanup_dir and cleanup_dir.exists():
            shutil.rmtree(cleanup_dir, ignore_errors=True)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Build a native Antigravity DEB package.")
    src_group = parser.add_mutually_exclusive_group(required=True)
    src_group.add_argument("--tarball", type=Path, help="Path to official Antigravity.tar.gz")
    src_group.add_argument("--extracted-dir", type=Path, help="Path to extracted Antigravity dir")
    parser.add_argument("--output-dir", type=Path, required=True)
    parser.add_argument("--arch", default="x86_64", choices=("x86_64", "amd64", "aarch64", "arm64"))
    parser.add_argument("--version", default=None)
    parser.add_argument("--build-id", default="0")
    parser.add_argument("--release", default="1")
    args = parser.parse_args(argv)

    deb_path = build_deb(
        output_dir=args.output_dir,
        arch=args.arch,
        version=args.version,
        build_id=args.build_id,
        release=args.release,
        tarball_path=args.tarball,
        extracted_dir=args.extracted_dir,
    )
    print(deb_path)
    return 0


if __name__ == "__main__":
    sys.exit(main())
