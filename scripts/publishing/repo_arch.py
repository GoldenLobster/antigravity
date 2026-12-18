"""Arch Linux Pacman repository metadata generator (`.db.tar.gz`, `.files.tar.gz`, `.sig`)."""

from __future__ import annotations

import base64
import hashlib
import io
from pathlib import Path
import shutil
import subprocess
import tarfile
from typing import Dict, List, Optional

from scripts.publishing.gpg_utils import gpg_detach_sign


def _read_pkginfo_and_files(pkg_path: Path) -> tuple[Dict[str, List[str]], List[str]]:
    """Inspect a `.pkg.tar.zst` archive via `tar -I zstd` and parse `.PKGINFO` + file list."""
    tar_bin = shutil.which("tar")
    zstd_bin = shutil.which("zstd")
    if not tar_bin or not zstd_bin:
        raise RuntimeError("`tar` and `zstd` are required to inspect Pacman packages")

    pkginfo_proc = subprocess.run(
        [tar_bin, "-I", zstd_bin, "-xOf", str(pkg_path), ".PKGINFO"],
        capture_output=True,
        text=True,
        check=True,
    )
    info: Dict[str, List[str]] = {}
    for line in pkginfo_proc.stdout.splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        k, v = line.split("=", 1)
        info.setdefault(k.strip(), []).append(v.strip())

    list_proc = subprocess.run(
        [tar_bin, "-I", zstd_bin, "-tf", str(pkg_path)],
        capture_output=True,
        text=True,
        check=True,
    )
    files = [
        line.lstrip("./")
        for line in list_proc.stdout.splitlines()
        if line and not line.startswith(".")
    ]
    return info, files


def _file_hashes(path: Path) -> tuple[str, str]:
    h_md5 = hashlib.md5()
    h_sha256 = hashlib.sha256()
    with open(path, "rb") as fp:
        while True:
            chunk = fp.read(1024 * 1024)
            if not chunk:
                break
            h_md5.update(chunk)
            h_sha256.update(chunk)
    return h_md5.hexdigest(), h_sha256.hexdigest()


def _format_desc_entry(
    pkg_path: Path,
    info: Dict[str, List[str]],
    pgpsig_b64: Optional[str] = None,
) -> bytes:
    """Format a Pacman repository `desc` file matching `repo-add` format."""
    md5, sha256 = _file_hashes(pkg_path)
    blocks: list[tuple[str, list[str]]] = [
        ("FILENAME", [pkg_path.name]),
        ("NAME", info.get("pkgname", ["antigravity"])),
        ("BASE", info.get("pkgbase", info.get("pkgname", ["antigravity"]))),
        ("VERSION", info.get("pkgver", ["0.0.0-1"])),
        ("DESC", info.get("pkgdesc", [""])),
        ("CSIZE", [str(pkg_path.stat().st_size)]),
        ("ISIZE", info.get("size", ["0"])),
        ("MD5SUM", [md5]),
        ("SHA256SUM", [sha256]),
    ]
    if pgpsig_b64:
        blocks.append(("PGPSIG", [pgpsig_b64]))
    for field, key in (
        ("URL", "url"),
        ("LICENSE", "license"),
        ("ARCH", "arch"),
        ("BUILDDATE", "builddate"),
        ("PACKAGER", "packager"),
        ("DEPENDS", "depend"),
        ("OPTDEPENDS", "optdepend"),
    ):
        vals = info.get(key)
        if vals:
            blocks.append((field, vals))

    lines: list[str] = []
    for header, values in blocks:
        lines.append(f"%{header}%")
        lines.extend(values)
        lines.append("")
    return ("\n".join(lines) + "\n").encode("utf-8")


def render_pacman_conf_snippet(base_url: str, repo_name: str = "linux-antigravity") -> str:
    """Render an `/etc/pacman.conf` repository block."""
    base = base_url.rstrip("/")
    return f"""[{repo_name}]
SigLevel = Required DatabaseOptional
Server = {base}/arch/$arch
"""


def build_pacman_repository(
    pkg_files: list[Path],
    repo_root: Path,
    *,
    repo_name: str = "linux-antigravity",
    gpg_key_id: Optional[str] = None,
    gpg_homedir: Optional[Path] = None,
    gpg_passphrase: Optional[str] = None,
) -> dict[str, Path]:
    """Build Pacman `.db.tar.gz` and `.files.tar.gz` repositories per architecture."""
    by_arch: Dict[str, List[tuple[Path, Dict[str, List[str]], List[str]]]] = {}
    for pkg_path in sorted(pkg_files):
        info, files = _read_pkginfo_and_files(pkg_path)
        arch = info.get("arch", ["x86_64"])[0]
        by_arch.setdefault(arch, []).append((pkg_path, info, files))

    db_paths: dict[str, Path] = {}
    for arch, entries in sorted(by_arch.items()):
        arch_dir = repo_root / arch
        arch_dir.mkdir(parents=True, exist_ok=True)

        db_tar_path = arch_dir / f"{repo_name}.db.tar.gz"
        files_tar_path = arch_dir / f"{repo_name}.files.tar.gz"

        with tarfile.open(db_tar_path, "w:gz") as db_tf, tarfile.open(
            files_tar_path, "w:gz"
        ) as files_tf:
            for src_pkg, info, pkg_file_list in entries:
                dst_pkg = arch_dir / src_pkg.name
                shutil.copy2(src_pkg, dst_pkg)

                pgpsig_b64: Optional[str] = None
                if gpg_key_id:
                    sig_path = dst_pkg.with_name(dst_pkg.name + ".sig")
                    gpg_detach_sign(
                        dst_pkg,
                        sig_path,
                        key_id=gpg_key_id,
                        armor=False,
                        gpg_homedir=gpg_homedir,
                        passphrase=gpg_passphrase,
                    )
                    pgpsig_b64 = base64.b64encode(sig_path.read_bytes()).decode("ascii")

                pkgname = info.get("pkgname", ["antigravity"])[0]
                pkgver = info.get("pkgver", ["0.0.0-1"])[0]
                entry_dir = f"{pkgname}-{pkgver}"

                desc_bytes = _format_desc_entry(dst_pkg, info, pgpsig_b64=pgpsig_b64)
                files_bytes = ("%FILES%\n" + "\n".join(pkg_file_list) + "\n").encode("utf-8")

                for tf_obj, payload_map in (
                    (db_tf, {f"{entry_dir}/desc": desc_bytes}),
                    (
                        files_tf,
                        {
                            f"{entry_dir}/desc": desc_bytes,
                            f"{entry_dir}/files": files_bytes,
                        },
                    ),
                ):
                    dir_ti = tarfile.TarInfo(name=entry_dir)
                    dir_ti.type = tarfile.DIRTYPE
                    dir_ti.mode = 0o755
                    tf_obj.addfile(dir_ti)
                    for name, content in payload_map.items():
                        ti = tarfile.TarInfo(name=name)
                        ti.size = len(content)
                        ti.mode = 0o644
                        tf_obj.addfile(ti, io.BytesIO(content))

        # Pacman fetches `<repo>.db` and `<repo>.files` (plain files work on static hosts like GitHub Pages)
        db_alias = arch_dir / f"{repo_name}.db"
        files_alias = arch_dir / f"{repo_name}.files"
        shutil.copy2(db_tar_path, db_alias)
        shutil.copy2(files_tar_path, files_alias)

        if gpg_key_id:
            db_sig = arch_dir / f"{repo_name}.db.tar.gz.sig"
            gpg_detach_sign(
                db_tar_path,
                db_sig,
                key_id=gpg_key_id,
                armor=False,
                gpg_homedir=gpg_homedir,
                passphrase=gpg_passphrase,
            )
            shutil.copy2(db_sig, arch_dir / f"{repo_name}.db.sig")

        db_paths[arch] = db_alias

    return db_paths
