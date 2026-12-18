"""Build a native RPM package for Fedora, RHEL, Rocky, AlmaLinux, and openSUSE."""

from __future__ import annotations

import argparse
from pathlib import Path
import shutil
import subprocess
import sys
import tarfile
import tempfile
from typing import Optional

from scripts.common.version import parse_version
from scripts.packaging.prepare_stage import REPO_ROOT, prepare_stage

SPEC_PATH = REPO_ROOT / "packaging" / "rpm" / "antigravity.spec"


def build_rpm(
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
    """Build an `.rpm` binary package via `rpmbuild` and return its output path."""
    rpmbuild_bin = shutil.which("rpmbuild")
    if not rpmbuild_bin:
        raise RuntimeError("`rpmbuild` not found in PATH; install rpm-build to build RPMs")

    if arch not in ("x86_64", "aarch64"):
        raise ValueError(f"Unsupported RPM architecture: {arch!r}")

    output_dir.mkdir(parents=True, exist_ok=True)
    cleanup_dir: Optional[Path] = None
    if work_dir is None:
        cleanup_dir = Path(tempfile.mkdtemp(prefix="antigravity-rpm-"))
        work_dir = cleanup_dir

    try:
        staged = prepare_stage(
            work_dir=work_dir / "staging",
            tarball_path=tarball_path,
            extracted_dir=extracted_dir,
            expected_version=version,
        )
        ver_obj = parse_version(version or staged.metadata.version, build_id)

        topdir = work_dir / "rpmbuild"
        for sub in ("BUILD", "BUILDROOT", "RPMS", "SOURCES", "SPECS", "SRPMS", "TMP"):
            (topdir / sub).mkdir(parents=True, exist_ok=True)

        # Create staged source tarball consumed by antigravity.spec
        src_tar = topdir / "SOURCES" / "antigravity-staged.tar.gz"
        with tarfile.open(src_tar, "w:gz", compresslevel=1) as tf:
            tf.add(staged.stage_root, arcname="stage")

        spec_copy = topdir / "SPECS" / "antigravity.spec"
        shutil.copy2(SPEC_PATH, spec_copy)

        cmd = [
            rpmbuild_bin,
            "-bb",
            "--target",
            arch,
            "--define",
            f"_topdir {topdir}",
            "--define",
            f"_tmppath {topdir / 'TMP'}",
            "--define",
            f"upstream_version {ver_obj.rpm_version}",
            "--define",
            f"upstream_release {release}",
            "--define",
            f"upstream_build_id {build_id}",
            "--define",
            "_binary_payload w2.zstdio",
            str(spec_copy),
        ]
        proc = subprocess.run(cmd, capture_output=True, text=True, check=False)
        if proc.returncode != 0:
            raise RuntimeError(
                f"rpmbuild failed (exit {proc.returncode}):\nSTDOUT:\n{proc.stdout}\nSTDERR:\n{proc.stderr}"
            )

        built_rpms = sorted((topdir / "RPMS").rglob("*.rpm"))
        if not built_rpms:
            raise RuntimeError("rpmbuild succeeded but no .rpm file was produced")

        built = built_rpms[0]
        dest = output_dir / built.name
        shutil.copy2(built, dest)
        return dest
    finally:
        if cleanup_dir and cleanup_dir.exists():
            shutil.rmtree(cleanup_dir, ignore_errors=True)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Build a native Antigravity RPM package.")
    src_group = parser.add_mutually_exclusive_group(required=True)
    src_group.add_argument("--tarball", type=Path, help="Path to official Antigravity.tar.gz")
    src_group.add_argument("--extracted-dir", type=Path, help="Path to extracted Antigravity dir")
    parser.add_argument("--output-dir", type=Path, required=True)
    parser.add_argument("--arch", default="x86_64", choices=("x86_64", "aarch64"))
    parser.add_argument("--version", default=None)
    parser.add_argument("--build-id", default="0")
    parser.add_argument("--release", default="1")
    args = parser.parse_args(argv)

    rpm_path = build_rpm(
        output_dir=args.output_dir,
        arch=args.arch,
        version=args.version,
        build_id=args.build_id,
        release=args.release,
        tarball_path=args.tarball,
        extracted_dir=args.extracted_dir,
    )
    print(rpm_path)
    return 0


if __name__ == "__main__":
    sys.exit(main())
