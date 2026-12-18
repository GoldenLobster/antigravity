"""Shared staging pipeline for all Linux Antigravity package formats.

Prepares a clean FHS-compliant staging tree:
  stage/
    opt/google-antigravity/             <- official extracted application files
    usr/bin/antigravity                 <- POSIX launcher wrapper
    usr/share/applications/antigravity.desktop
    usr/share/icons/hicolor/512x512/apps/antigravity.png
    usr/share/licenses/antigravity/NOTICE.txt
"""

from __future__ import annotations

from dataclasses import dataclass
import os
from pathlib import Path
import shutil
import subprocess
from typing import Optional

from scripts.common.archive import (
    AppMetadata,
    discover_application_metadata,
    extract_official_icon,
    safe_extract_tar,
)

REPO_ROOT = Path(__file__).resolve().parents[2]
DESKTOP_TEMPLATE = REPO_ROOT / "packaging" / "common" / "antigravity.desktop.in"
LAUNCHER_TEMPLATE = REPO_ROOT / "packaging" / "common" / "antigravity-launcher.sh"

NOTICE_TEXT = """Google Antigravity is proprietary software owned by Google LLC.
Use of Google Antigravity is governed by the Google Terms of Service and the
Google Antigravity Additional Terms of Service:
  https://antigravity.google/terms

Bundled Electron and Chromium third-party license notices are located at:
  /opt/google-antigravity/LICENSE.electron.txt
  /opt/google-antigravity/LICENSES.chromium.html

This package was produced by the unofficial, community-maintained Linux
Antigravity project (MIT-licensed packaging scripts). It is not affiliated
with, endorsed by, or maintained by Google LLC.
"""


@dataclass
class StagedPackage:
    """Result of preparing a staged FHS root for packaging."""

    stage_root: Path
    metadata: AppMetadata
    desktop_file: Path
    launcher_file: Path
    icon_files: list[Path]


def render_desktop_entry(metadata: AppMetadata) -> str:
    """Render `antigravity.desktop` from the shared template using discovered metadata."""
    template = DESKTOP_TEMPLATE.read_text(encoding="utf-8")
    return (
        template.replace("@PRODUCT_NAME@", metadata.product_name)
        .replace("@DESCRIPTION@", metadata.description)
        .replace("@STARTUP_WM_CLASS@", metadata.startup_wm_class)
    )


def render_launcher_script(metadata: AppMetadata) -> str:
    """Render `/usr/bin/antigravity` pointing to the discovered internal executable."""
    template = LAUNCHER_TEMPLATE.read_text(encoding="utf-8")
    return template.replace("@EXECUTABLE_RELPATH@", metadata.executable_relpath)


def validate_desktop_file(desktop_path: Path) -> None:
    """Run `desktop-file-validate` when installed on the build host."""
    validator = shutil.which("desktop-file-validate")
    if not validator:
        return
    proc = subprocess.run(
        [validator, str(desktop_path)],
        capture_output=True,
        text=True,
        check=False,
    )
    if proc.returncode != 0:
        raise RuntimeError(
            f"desktop-file-validate failed for {desktop_path}:\n{proc.stdout}\n{proc.stderr}"
        )


def _generate_additional_icon_sizes(base_png: Path, hicolor_root: Path) -> list[Path]:
    """Optionally generate additional hicolor PNG icon sizes if Pillow is installed."""
    created: list[Path] = []
    try:
        from PIL import Image  # type: ignore
    except ImportError:
        return created

    with Image.open(base_png) as img:
        for size in (256, 128, 64, 48, 32):
            if img.width < size or img.height < size:
                continue
            target = hicolor_root / f"{size}x{size}" / "apps" / "antigravity.png"
            target.parent.mkdir(parents=True, exist_ok=True)
            resized = img.resize((size, size), Image.Resampling.LANCZOS)
            resized.save(target, format="PNG")
            os.chmod(target, 0o644)
            created.append(target)
    return created


def prepare_stage(
    *,
    work_dir: Path,
    tarball_path: Optional[Path] = None,
    extracted_dir: Optional[Path] = None,
    expected_version: Optional[str] = None,
) -> StagedPackage:
    """Safely extract (if needed) and build the canonical FHS staging tree."""
    if not tarball_path and not extracted_dir:
        raise ValueError("Either tarball_path or extracted_dir must be provided")

    work_dir.mkdir(parents=True, exist_ok=True)
    stage_root = work_dir / "stage"
    if stage_root.exists():
        shutil.rmtree(stage_root)
    stage_root.mkdir(parents=True, exist_ok=True)

    if extracted_dir is not None:
        app_src = extracted_dir
    else:
        assert tarball_path is not None
        extract_root = work_dir / "extracted"
        if extract_root.exists():
            shutil.rmtree(extract_root)
        app_src = safe_extract_tar(tarball_path, extract_root)

    metadata = discover_application_metadata(app_src, expected_version=expected_version)

    # 1. Copy application tree into /opt/google-antigravity
    opt_dest = stage_root / "opt" / "google-antigravity"
    opt_dest.parent.mkdir(parents=True, exist_ok=True)
    shutil.copytree(app_src, opt_dest, symlinks=True)

    # 2. Install system-wide launcher /usr/bin/antigravity
    launcher_path = stage_root / "usr" / "bin" / "antigravity"
    launcher_path.parent.mkdir(parents=True, exist_ok=True)
    launcher_path.write_text(render_launcher_script(metadata), encoding="utf-8")
    os.chmod(launcher_path, 0o755)

    # 3. Install desktop entry /usr/share/applications/antigravity.desktop
    desktop_path = stage_root / "usr" / "share" / "applications" / "antigravity.desktop"
    desktop_path.parent.mkdir(parents=True, exist_ok=True)
    desktop_path.write_text(render_desktop_entry(metadata), encoding="utf-8")
    os.chmod(desktop_path, 0o644)
    validate_desktop_file(desktop_path)

    # 4. Extract official icon into hicolor theme directory
    hicolor_root = stage_root / "usr" / "share" / "icons" / "hicolor"
    tmp_icon = work_dir / "official_icon.png"
    _, (width, height) = extract_official_icon(opt_dest, tmp_icon)
    icon_dir = hicolor_root / f"{width}x{height}" / "apps"
    icon_dir.mkdir(parents=True, exist_ok=True)
    primary_icon = icon_dir / "antigravity.png"
    shutil.copy2(tmp_icon, primary_icon)
    os.chmod(primary_icon, 0o644)

    icon_files = [primary_icon]
    icon_files.extend(_generate_additional_icon_sizes(primary_icon, hicolor_root))

    # 5. Install license / proprietary terms notice
    notice_path = stage_root / "usr" / "share" / "licenses" / "antigravity" / "NOTICE.txt"
    notice_path.parent.mkdir(parents=True, exist_ok=True)
    notice_path.write_text(NOTICE_TEXT, encoding="utf-8")
    os.chmod(notice_path, 0o644)

    return StagedPackage(
        stage_root=stage_root,
        metadata=metadata,
        desktop_file=desktop_path,
        launcher_file=launcher_path,
        icon_files=icon_files,
    )
