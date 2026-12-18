"""Safe archive extraction, ASAR inspection, and application metadata discovery.

Security guarantees:
- Rejects absolute paths, path traversal (`..`), device nodes, and FIFOs.
- Validates symlink and hardlink targets so they cannot escape the extraction root.
- Strips setuid/setgid bits during extraction (packaging scripts explicitly set
  sandbox permissions only where required).
- Never executes any file or script contained inside an upstream archive.
"""

from __future__ import annotations

from dataclasses import dataclass, field
import json
import os
from pathlib import Path, PurePosixPath
import shutil
import stat
import struct
import tarfile
from typing import Any, Dict, List, Optional


class ArchiveSecurityError(ValueError):
    """Raised when an archive contains unsafe entries (traversal, devices, etc.)."""


class ApplicationDiscoveryError(RuntimeError):
    """Raised when expected Antigravity application artifacts cannot be located."""


@dataclass
class AppMetadata:
    """Discovered metadata from an extracted Google Antigravity archive."""

    root_dir: Path
    executable_relpath: str
    app_name: str
    product_name: str
    version: str
    description: str
    homepage: str
    desktop_name: str
    startup_wm_class: str
    electron_version: Optional[str] = None
    has_chrome_sandbox: bool = False
    has_language_server: bool = False
    app_update_yml: Optional[str] = None
    icon_source: Optional[str] = None
    icon_dimensions: Optional[tuple[int, int]] = None
    protocol_schemes: List[str] = field(default_factory=lambda: ["x-scheme-handler/antigravity"])


def _validate_member_path(name: str) -> PurePosixPath:
    """Validate a tar member path and return its normalized PurePosixPath."""
    if not name or "\x00" in name:
        raise ArchiveSecurityError(f"Invalid archive member name: {name!r}")

    raw = PurePosixPath(name)
    if raw.is_absolute():
        raise ArchiveSecurityError(f"Absolute path not permitted in archive: {name!r}")

    cleaned_parts: list[str] = []
    for part in raw.parts:
        if part in ("", "."):
            continue
        if part == "..":
            raise ArchiveSecurityError(f"Path traversal not permitted in archive: {name!r}")
        cleaned_parts.append(part)

    if not cleaned_parts:
        raise ArchiveSecurityError(f"Empty normalized member path: {name!r}")

    return PurePosixPath(*cleaned_parts)


def _ensure_within_root(dest_root: Path, target: Path, context: str) -> None:
    """Ensure `target` resolves inside `dest_root`."""
    resolved_root = dest_root.resolve()
    resolved_target = target.resolve()
    try:
        resolved_target.relative_to(resolved_root)
    except ValueError as exc:
        raise ArchiveSecurityError(
            f"Archive entry {context!r} escapes destination directory: {resolved_target}"
        ) from exc


def safe_extract_tar(archive_path: Path, dest_dir: Path) -> Path:
    """Safely extract a `.tar.gz` (or `.tar*`) archive into `dest_dir`.

    Returns the discovered application root directory inside `dest_dir`.
    """
    dest_dir.mkdir(parents=True, exist_ok=True)
    resolved_dest = dest_dir.resolve()

    with tarfile.open(archive_path, "r:*") as tf:
        members = tf.getmembers()
        if not members:
            raise ArchiveSecurityError("Archive is empty")

        for member in members:
            if member.isdev() or member.ischr() or member.isblk() or member.isfifo():
                raise ArchiveSecurityError(
                    f"Special file type not permitted in archive: {member.name!r}"
                )

            rel = _validate_member_path(member.name)
            target_path = resolved_dest.joinpath(*rel.parts)
            _ensure_within_root(resolved_dest, target_path, member.name)

            if member.issym():
                link_target = PurePosixPath(member.linkname)
                if link_target.is_absolute():
                    raise ArchiveSecurityError(
                        f"Absolute symlink not permitted: {member.name!r} -> {member.linkname!r}"
                    )
                resolved_link = (target_path.parent / member.linkname).resolve()
                _ensure_within_root(resolved_dest, resolved_link, f"symlink {member.name}")
                target_path.parent.mkdir(parents=True, exist_ok=True)
                if target_path.exists() or target_path.is_symlink():
                    target_path.unlink()
                os.symlink(member.linkname, target_path)
            elif member.islnk():
                link_rel = _validate_member_path(member.linkname)
                link_source = resolved_dest.joinpath(*link_rel.parts)
                _ensure_within_root(resolved_dest, link_source, f"hardlink {member.name}")
                target_path.parent.mkdir(parents=True, exist_ok=True)
                if target_path.exists() or target_path.is_symlink():
                    target_path.unlink()
                os.link(link_source, target_path)
            elif member.isdir():
                target_path.mkdir(parents=True, exist_ok=True)
                safe_mode = (member.mode & 0o777) | 0o700
                os.chmod(target_path, safe_mode)
            elif member.isfile():
                target_path.parent.mkdir(parents=True, exist_ok=True)
                src_fp = tf.extractfile(member)
                if src_fp is None:
                    raise ArchiveSecurityError(f"Unable to read file member: {member.name!r}")
                with src_fp, open(target_path, "wb") as out_fp:
                    shutil.copyfileobj(src_fp, out_fp, length=1024 * 1024)
                # Strip setuid/setgid/sticky bits; keep standard rwx bits
                safe_mode = member.mode & 0o777
                if safe_mode == 0:
                    safe_mode = 0o644
                os.chmod(target_path, safe_mode)
            else:
                raise ArchiveSecurityError(
                    f"Unsupported tar entry type for {member.name!r} (type={member.type!r})"
                )

    entries = sorted(p for p in resolved_dest.iterdir())
    if len(entries) == 1 and entries[0].is_dir():
        return entries[0]
    return resolved_dest


def _read_asar_index(asar_path: Path) -> tuple[int, Dict[str, Any]]:
    """Parse an Electron ASAR archive header and return (data_offset, flat_file_map)."""
    with open(asar_path, "rb") as fp:
        hdr = fp.read(16)
        if len(hdr) < 16:
            raise ApplicationDiscoveryError(f"Truncated ASAR header in {asar_path}")
        _, header_size, _, json_len = struct.unpack("<IIII", hdr)
        raw_json = fp.read(json_len)
        if len(raw_json) != json_len:
            raise ApplicationDiscoveryError(f"Truncated ASAR JSON index in {asar_path}")
        meta = json.loads(raw_json.decode("utf-8"))
        base_offset = 8 + header_size

    flat: Dict[str, Any] = {}

    def walk(node: Dict[str, Any], prefix: str = "") -> None:
        for name, entry in node.get("files", {}).items():
            key = f"{prefix}/{name}" if prefix else name
            if "files" in entry:
                walk(entry, key)
            else:
                flat[key] = entry

    walk(meta)
    return base_offset, flat


def read_asar_member(asar_path: Path, member_path: str) -> bytes:
    """Read a file from inside an Electron `app.asar` archive."""
    base_offset, flat = _read_asar_index(asar_path)
    if member_path not in flat:
        raise FileNotFoundError(f"{member_path!r} not found in {asar_path}")
    entry = flat[member_path]
    if entry.get("unpacked"):
        unpacked_path = asar_path.with_name(asar_path.name + ".unpacked") / member_path
        return unpacked_path.read_bytes()
    offset = int(entry["offset"])
    size = int(entry["size"])
    with open(asar_path, "rb") as fp:
        fp.seek(base_offset + offset)
        data = fp.read(size)
    if len(data) != size:
        raise ApplicationDiscoveryError(
            f"Truncated ASAR member {member_path!r} (expected {size}, got {len(data)})"
        )
    return data


def _is_elf_executable(path: Path) -> bool:
    """Return True if path is a regular ELF binary with at least one execute bit."""
    if not path.is_file() or path.is_symlink():
        return False
    mode = path.stat().st_mode
    if not (mode & (stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)):
        return False
    try:
        with open(path, "rb") as fp:
            return fp.read(4) == b"\x7fELF"
    except OSError:
        return False


def _png_dimensions(png_bytes: bytes) -> Optional[tuple[int, int]]:
    """Extract (width, height) from PNG IHDR header."""
    if len(png_bytes) < 24 or png_bytes[:8] != b"\x89PNG\r\n\x1a\n":
        return None
    w, h = struct.unpack(">II", png_bytes[16:24])
    return (int(w), int(h))


def extract_official_icon(app_root: Path, output_png: Path) -> tuple[str, tuple[int, int]]:
    """Extract the official PNG application icon from `app.asar` or the app tree.

    Returns (source_description, (width, height)).
    """
    asar_path = app_root / "resources" / "app.asar"
    if asar_path.is_file():
        for candidate in ("icon.png", "resources/icon.png", "assets/icon.png"):
            try:
                png_data = read_asar_member(asar_path, candidate)
            except FileNotFoundError:
                continue
            dims = _png_dimensions(png_data)
            if dims is not None:
                output_png.parent.mkdir(parents=True, exist_ok=True)
                output_png.write_bytes(png_data)
                return (f"resources/app.asar:{candidate}", dims)

    # Fallback: check filesystem PNG icons inside the extracted archive
    for candidate_rel in ("icon.png", "resources/icon.png", "resources/app/icon.png"):
        candidate_path = app_root / candidate_rel
        if candidate_path.is_file():
            png_data = candidate_path.read_bytes()
            dims = _png_dimensions(png_data)
            if dims is not None:
                output_png.parent.mkdir(parents=True, exist_ok=True)
                output_png.write_bytes(png_data)
                return (candidate_rel, dims)

    raise ApplicationDiscoveryError(
        f"Could not locate an official PNG icon inside {app_root}"
    )


def discover_application_metadata(app_root: Path, expected_version: Optional[str] = None) -> AppMetadata:
    """Inspect an extracted Antigravity directory and discover executable, version, and metadata."""
    # 1. Discover main executable dynamically (never hardcode without checking)
    preferred_names = ("antigravity-app", "antigravity", "Antigravity")
    ignored_helpers = {"chrome-sandbox", "chrome_crashpad_handler"}
    executable: Optional[Path] = None

    for name in preferred_names:
        cand = app_root / name
        if _is_elf_executable(cand):
            executable = cand
            break

    if executable is None:
        # Fallback: find largest top-level ELF binary that is not a helper or shared library
        elf_candidates = [
            p
            for p in sorted(app_root.iterdir())
            if _is_elf_executable(p)
            and p.name not in ignored_helpers
            and not p.name.endswith(".so")
            and ".so." not in p.name
        ]
        if elf_candidates:
            executable = max(elf_candidates, key=lambda p: p.stat().st_size)

    if executable is None:
        raise ApplicationDiscoveryError(
            f"Could not discover Antigravity ELF executable in {app_root}"
        )

    # 2. Read package.json from resources/app.asar if available
    pkg_meta: Dict[str, Any] = {}
    asar_path = app_root / "resources" / "app.asar"
    if asar_path.is_file():
        try:
            raw_pkg = read_asar_member(asar_path, "package.json")
            pkg_meta = json.loads(raw_pkg.decode("utf-8"))
        except Exception:
            pkg_meta = {}

    product_name = str(pkg_meta.get("productName") or "Antigravity")
    app_name = str(pkg_meta.get("name") or "antigravity")
    version = str(pkg_meta.get("version") or expected_version or "0.0.0")
    description = str(
        pkg_meta.get("description") or "Google Antigravity - Agentic Desktop Application"
    )
    homepage = str(pkg_meta.get("homepage") or "https://antigravity.google")
    desktop_name = str(pkg_meta.get("desktopName") or "antigravity.desktop")

    electron_version: Optional[str] = None
    version_file = app_root / "version"
    if version_file.is_file():
        electron_version = version_file.read_text(encoding="utf-8", errors="replace").strip()

    app_update_yml: Optional[str] = None
    update_yml_path = app_root / "resources" / "app-update.yml"
    if update_yml_path.is_file():
        app_update_yml = update_yml_path.read_text(encoding="utf-8", errors="replace").strip()

    icon_source: Optional[str] = None
    icon_dims: Optional[tuple[int, int]] = None
    if asar_path.is_file():
        try:
            png_bytes = read_asar_member(asar_path, "icon.png")
            dims = _png_dimensions(png_bytes)
            if dims:
                icon_source = "resources/app.asar:icon.png"
                icon_dims = dims
        except FileNotFoundError:
            pass

    return AppMetadata(
        root_dir=app_root,
        executable_relpath=executable.relative_to(app_root).as_posix(),
        app_name=app_name,
        product_name=product_name,
        version=version,
        description=description,
        homepage=homepage,
        desktop_name=desktop_name,
        startup_wm_class=product_name,
        electron_version=electron_version,
        has_chrome_sandbox=(app_root / "chrome-sandbox").is_file(),
        has_language_server=(app_root / "resources" / "bin" / "language_server").is_file(),
        app_update_yml=app_update_yml,
        icon_source=icon_source,
        icon_dimensions=icon_dims,
    )
