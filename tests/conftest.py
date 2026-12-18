"""Shared pytest fixtures for Linux Antigravity packaging and repository tests."""

from __future__ import annotations

import json
import os
from pathlib import Path
import struct
import tarfile
import zlib

import pytest


def _make_minimal_png(width: int = 512, height: int = 512) -> bytes:
    """Create a valid minimal 1-color RGBA PNG with the given dimensions."""

    def chunk(tag: bytes, data: bytes) -> bytes:
        crc = zlib.crc32(tag + data) & 0xFFFFFFFF
        return struct.pack(">I", len(data)) + tag + data + struct.pack(">I", crc)

    ihdr = struct.pack(">IIBBBBB", width, height, 8, 6, 0, 0, 0)
    # Minimal compressed zero image data
    raw_row = b"\x00" + (b"\x20\x60\xf0\xff" * width)
    idat = zlib.compress(raw_row * height, level=1)
    return b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", ihdr) + chunk(b"IDAT", idat) + chunk(b"IEND", b"")


def _build_asar(files: dict[str, bytes]) -> bytes:
    """Build a valid Electron ASAR archive in memory."""
    payload = bytearray()
    index_files: dict[str, dict[str, object]] = {}
    for name, content in files.items():
        offset = len(payload)
        payload.extend(content)
        index_files[name] = {"size": len(content), "offset": str(offset)}

    header_json = json.dumps({"files": index_files}).encode("utf-8")
    pad = (4 - (len(header_json) % 4)) % 4
    padded_json = header_json + (b"\x00" * pad)
    header_object_size = 4 + len(padded_json)
    header_size = 4 + header_object_size

    prefix = struct.pack("<IIII", 4, header_size, header_object_size, len(header_json))
    return prefix + padded_json + bytes(payload)


def create_synthetic_antigravity_tree(
    base_dir: Path,
    version: str = "2.42.0",
    arch_suffix: str = "x64",
) -> Path:
    """Create a realistic synthetic extracted Google Antigravity directory."""
    app_dir = base_dir / f"Antigravity-{arch_suffix}"
    (app_dir / "resources" / "bin").mkdir(parents=True, exist_ok=True)
    (app_dir / "locales").mkdir(parents=True, exist_ok=True)

    # Tiny valid ELF magic header for executable discovery
    elf_stub = b"\x7fELF\x02\x01\x01\x00" + (b"\x00" * 56)
    exe = app_dir / "antigravity-app"
    exe.write_bytes(elf_stub + b"antigravity-app-binary")
    os.chmod(exe, 0o755)

    sandbox = app_dir / "chrome-sandbox"
    sandbox.write_bytes(elf_stub + b"chrome-sandbox")
    os.chmod(sandbox, 0o755)

    ls_bin = app_dir / "resources" / "bin" / "language_server"
    ls_bin.write_bytes(elf_stub + b"language_server")
    os.chmod(ls_bin, 0o755)

    (app_dir / "version").write_text("44.9.1\n", encoding="utf-8")
    (app_dir / "LICENSE.electron.txt").write_text("MIT Electron\n", encoding="utf-8")
    (app_dir / "LICENSES.chromium.html").write_text("<html>Chromium</html>\n", encoding="utf-8")
    (app_dir / "resources" / "app-update.yml").write_text(
        "provider: generic\n"
        "url: https://antigravity-hub-auto-updater-974169037036.us-central1.run.app/manifest/\n"
        "updaterCacheDirName: antigravity-updater\n",
        encoding="utf-8",
    )

    pkg_json = json.dumps(
        {
            "name": "antigravity",
            "productName": "Antigravity",
            "desktopName": "antigravity-app.desktop",
            "version": version,
            "description": "Antigravity - Agentic Desktop Application",
            "homepage": "https://antigravity.google",
        }
    ).encode("utf-8")

    asar_bytes = _build_asar(
        {
            "package.json": pkg_json,
            "icon.png": _make_minimal_png(512, 512),
        }
    )
    (app_dir / "resources" / "app.asar").write_bytes(asar_bytes)
    return app_dir


@pytest.fixture()
def synthetic_antigravity_tarball(tmp_path: Path) -> Path:
    """Create a synthetic official-layout Antigravity.tar.gz fixture."""
    src = create_synthetic_antigravity_tree(tmp_path / "src", version="2.42.0")
    tar_path = tmp_path / "Antigravity-2.42.0-x64.tar.gz"
    with tarfile.open(tar_path, "w:gz") as tf:
        tf.add(src, arcname=src.name)
    return tar_path
