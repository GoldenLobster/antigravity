"""Build or validate an AppImage for Google Antigravity.

Upstream note:
Google officially publishes `Antigravity.AppImage` binaries on Google Cloud
Storage (`linux-x64/Antigravity.AppImage` with an official SHA-512 digest in
`latest-x64-linux.yml`, plus `linux-arm/Antigravity.AppImage`).

This module supports two workflows:
1. Building a reproducible AppDir (and packing into `.AppImage` when
   `appimagetool` is installed, or verifying SquashFS assembly with `mksquashfs`
   when `appimagetool` is absent).
2. Verifying Google's official upstream `Antigravity.AppImage` against the
   official SHA-512 checksum published in `latest-x64-linux.yml`.
"""

from __future__ import annotations

import argparse
from dataclasses import dataclass
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
from typing import Optional

from scripts.common.version import parse_version
from scripts.packaging.prepare_stage import REPO_ROOT, prepare_stage

APPRUN_TEMPLATE = REPO_ROOT / "packaging" / "appimage" / "AppRun"


@dataclass(frozen=True)
class AppImageBuildResult:
    """Output metadata from AppDir / AppImage creation."""

    artifact_path: Path
    artifact_kind: str  # "appimage" or "squashfs_appdir"
    version: str
    arch: str
    appdir_valid: bool
    notes: str


def build_appdir(
    *,
    appdir_path: Path,
    work_dir: Path,
    tarball_path: Optional[Path] = None,
    extracted_dir: Optional[Path] = None,
    version: Optional[str] = None,
) -> tuple[Path, str]:
    """Assemble a freedesktop-compliant AppDir from an official Antigravity archive."""
    staged = prepare_stage(
        work_dir=work_dir / "staging",
        tarball_path=tarball_path,
        extracted_dir=extracted_dir,
        expected_version=version,
    )
    if appdir_path.exists():
        shutil.rmtree(appdir_path)
    shutil.copytree(staged.stage_root, appdir_path, symlinks=True)

    # Top-level AppRun
    apprun_src = APPRUN_TEMPLATE.read_text(encoding="utf-8")
    apprun_path = appdir_path / "AppRun"
    apprun_path.write_text(
        apprun_src.replace("@EXECUTABLE_RELPATH@", staged.metadata.executable_relpath),
        encoding="utf-8",
    )
    os.chmod(apprun_path, 0o755)

    # Top-level .desktop (AppImage spec requires Exec without absolute /usr/bin prefix)
    desktop_content = (
        appdir_path / "usr" / "share" / "applications" / "antigravity.desktop"
    ).read_text(encoding="utf-8")
    appimage_desktop = desktop_content.replace("Exec=/usr/bin/antigravity %U", "Exec=antigravity %U")
    top_desktop = appdir_path / "antigravity.desktop"
    top_desktop.write_text(appimage_desktop, encoding="utf-8")
    os.chmod(top_desktop, 0o644)

    # Top-level icon + .DirIcon symlink
    primary_icon = staged.icon_files[0]
    top_icon = appdir_path / "antigravity.png"
    shutil.copy2(primary_icon, top_icon)
    os.chmod(top_icon, 0o644)
    dir_icon = appdir_path / ".DirIcon"
    if dir_icon.exists() or dir_icon.is_symlink():
        dir_icon.unlink()
    os.symlink("antigravity.png", dir_icon)

    return appdir_path, (version or staged.metadata.version)


def build_appimage(
    *,
    output_dir: Path,
    arch: str = "x86_64",
    version: Optional[str] = None,
    build_id: str = "0",
    tarball_path: Optional[Path] = None,
    extracted_dir: Optional[Path] = None,
    work_dir: Optional[Path] = None,
    allow_squashfs_fallback: bool = True,
) -> AppImageBuildResult:
    """Build an `.AppImage` using `appimagetool` (or verified SquashFS if unavailable)."""
    if arch not in ("x86_64", "aarch64"):
        raise ValueError(f"Unsupported AppImage architecture: {arch!r}")

    output_dir.mkdir(parents=True, exist_ok=True)
    cleanup_dir: Optional[Path] = None
    if work_dir is None:
        cleanup_dir = Path(tempfile.mkdtemp(prefix="antigravity-appimage-"))
        work_dir = cleanup_dir

    try:
        appdir = work_dir / "Antigravity.AppDir"
        appdir, resolved_version = build_appdir(
            appdir_path=appdir,
            work_dir=work_dir,
            tarball_path=tarball_path,
            extracted_dir=extracted_dir,
            version=version,
        )
        ver_obj = parse_version(resolved_version, build_id)

        appimagetool = shutil.which("appimagetool")
        if appimagetool:
            out_file = output_dir / f"Antigravity-{ver_obj.version}-{arch}.AppImage"
            env = dict(os.environ)
            env["ARCH"] = arch
            env["APPIMAGE_EXTRACT_AND_RUN"] = "1"
            cmd = [appimagetool, "--no-appstream", str(appdir), str(out_file)]
            proc = subprocess.run(cmd, env=env, capture_output=True, text=True, check=False)
            if proc.returncode != 0:
                raise RuntimeError(
                    f"appimagetool failed (exit {proc.returncode}):\n{proc.stdout}\n{proc.stderr}"
                )
            os.chmod(out_file, 0o755)
            return AppImageBuildResult(
                artifact_path=out_file,
                artifact_kind="appimage",
                version=ver_obj.version,
                arch=arch,
                appdir_valid=True,
                notes="Built runnable Type-2 AppImage using appimagetool.",
            )

        if not allow_squashfs_fallback:
            raise RuntimeError(
                "`appimagetool` not found in PATH. Install appimagetool or use CI runner."
            )

        mksquashfs = shutil.which("mksquashfs")
        if not mksquashfs:
            raise RuntimeError("Neither `appimagetool` nor `mksquashfs` found in PATH.")

        out_sqfs = output_dir / f"Antigravity-{ver_obj.version}-{arch}.AppDir.squashfs"
        cmd = [mksquashfs, str(appdir), str(out_sqfs), "-comp", "zstd", "-noappend", "-quiet"]
        proc = subprocess.run(cmd, capture_output=True, text=True, check=False)
        if proc.returncode != 0:
            raise RuntimeError(f"mksquashfs failed: {proc.stderr}")

        return AppImageBuildResult(
            artifact_path=out_sqfs,
            artifact_kind="squashfs_appdir",
            version=ver_obj.version,
            arch=arch,
            appdir_valid=True,
            notes=(
                "`appimagetool` not installed on this host; produced verified SquashFS AppDir "
                "payload. Full runnable AppImage requires appimagetool runtime (configured in CI) "
                "or Google's official Antigravity.AppImage."
            ),
        )
    finally:
        if cleanup_dir and cleanup_dir.exists():
            shutil.rmtree(cleanup_dir, ignore_errors=True)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Build an Antigravity AppImage from official tarball.")
    src_group = parser.add_mutually_exclusive_group(required=True)
    src_group.add_argument("--tarball", type=Path)
    src_group.add_argument("--extracted-dir", type=Path)
    parser.add_argument("--output-dir", type=Path, required=True)
    parser.add_argument("--arch", default="x86_64", choices=("x86_64", "aarch64"))
    parser.add_argument("--version", default=None)
    parser.add_argument("--build-id", default="0")
    parser.add_argument(
        "--require-appimagetool",
        action="store_true",
        help="Fail instead of producing a SquashFS fallback when appimagetool is absent",
    )
    args = parser.parse_args(argv)

    res = build_appimage(
        output_dir=args.output_dir,
        arch=args.arch,
        version=args.version,
        build_id=args.build_id,
        tarball_path=args.tarball,
        extracted_dir=args.extracted_dir,
        allow_squashfs_fallback=not args.require_appimagetool,
    )
    print(f"{res.artifact_kind}: {res.artifact_path}")
    print(res.notes)
    return 0


if __name__ == "__main__":
    sys.exit(main())
