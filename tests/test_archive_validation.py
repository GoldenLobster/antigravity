"""Tests for safe archive extraction, security checks, and metadata discovery."""

from __future__ import annotations

import io
from pathlib import Path
import tarfile

import pytest

from scripts.common.archive import (
    ArchiveSecurityError,
    discover_application_metadata,
    extract_official_icon,
    safe_extract_tar,
)


def _make_tar_with_member(path: Path, info: tarfile.TarInfo, content: bytes = b"") -> Path:
    with tarfile.open(path, "w:gz") as tf:
        if info.isfile():
            info.size = len(content)
            tf.addfile(info, io.BytesIO(content))
        else:
            tf.addfile(info)
    return path


def test_rejects_path_traversal(tmp_path: Path) -> None:
    ti = tarfile.TarInfo(name="Antigravity-x64/../../etc/evil")
    archive = _make_tar_with_member(tmp_path / "traversal.tar.gz", ti, b"boom")
    with pytest.raises(ArchiveSecurityError, match="Path traversal"):
        safe_extract_tar(archive, tmp_path / "out")


def test_rejects_absolute_path(tmp_path: Path) -> None:
    ti = tarfile.TarInfo(name="/etc/passwd")
    archive = _make_tar_with_member(tmp_path / "abs.tar.gz", ti, b"boom")
    with pytest.raises(ArchiveSecurityError, match="Absolute path"):
        safe_extract_tar(archive, tmp_path / "out")


def test_rejects_escaping_symlink(tmp_path: Path) -> None:
    ti = tarfile.TarInfo(name="Antigravity-x64/escape")
    ti.type = tarfile.SYMTYPE
    ti.linkname = "../../../../etc/shadow"
    archive = _make_tar_with_member(tmp_path / "symlink.tar.gz", ti)
    with pytest.raises(ArchiveSecurityError, match="escapes destination"):
        safe_extract_tar(archive, tmp_path / "out")


def test_rejects_fifo_device(tmp_path: Path) -> None:
    ti = tarfile.TarInfo(name="Antigravity-x64/pipe")
    ti.type = tarfile.FIFOTYPE
    archive = _make_tar_with_member(tmp_path / "fifo.tar.gz", ti)
    with pytest.raises(ArchiveSecurityError, match="Special file type"):
        safe_extract_tar(archive, tmp_path / "out")


def test_strips_setuid_bits_on_extraction(tmp_path: Path) -> None:
    ti = tarfile.TarInfo(name="Antigravity-x64/helper")
    ti.mode = 0o4755
    archive = _make_tar_with_member(tmp_path / "suid.tar.gz", ti, b"data")
    root = safe_extract_tar(archive, tmp_path / "out")
    extracted = root / "helper"
    assert (extracted.stat().st_mode & 0o6000) == 0


def test_discovers_executable_metadata_and_official_icon(
    synthetic_antigravity_tarball: Path, tmp_path: Path
) -> None:
    root = safe_extract_tar(synthetic_antigravity_tarball, tmp_path / "extract")
    meta = discover_application_metadata(root)
    assert meta.executable_relpath == "antigravity-app"
    assert meta.product_name == "Antigravity"
    assert meta.version == "2.42.0"
    assert meta.electron_version == "44.9.1"
    assert meta.has_chrome_sandbox is True
    assert meta.has_language_server is True
    assert meta.icon_dimensions == (512, 512)

    icon_out = tmp_path / "icon.png"
    src, dims = extract_official_icon(root, icon_out)
    assert src == "resources/app.asar:icon.png"
    assert dims == (512, 512)
    assert icon_out.read_bytes()[:8] == b"\x89PNG\r\n\x1a\n"
