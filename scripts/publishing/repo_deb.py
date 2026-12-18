"""APT repository metadata generator (`dists/`, `pool/`, `Release`, `InRelease`)."""

from __future__ import annotations

from datetime import datetime, timezone
import gzip
import hashlib
from pathlib import Path
import shutil
import subprocess
from typing import Optional

from scripts.publishing.gpg_utils import gpg_clearsign, gpg_detach_sign


def _hashes_for_bytes(data: bytes) -> dict[str, str]:
    return {
        "md5": hashlib.md5(data).hexdigest(),
        "sha1": hashlib.sha1(data).hexdigest(),
        "sha256": hashlib.sha256(data).hexdigest(),
        "sha512": hashlib.sha512(data).hexdigest(),
    }


def _hashes_for_file(path: Path) -> dict[str, str]:
    h_md5 = hashlib.md5()
    h_sha1 = hashlib.sha1()
    h_sha256 = hashlib.sha256()
    h_sha512 = hashlib.sha512()
    with open(path, "rb") as fp:
        while True:
            chunk = fp.read(1024 * 1024)
            if not chunk:
                break
            h_md5.update(chunk)
            h_sha1.update(chunk)
            h_sha256.update(chunk)
            h_sha512.update(chunk)
    return {
        "md5": h_md5.hexdigest(),
        "sha1": h_sha1.hexdigest(),
        "sha256": h_sha256.hexdigest(),
        "sha512": h_sha512.hexdigest(),
    }


def _extract_deb_control(deb_path: Path) -> tuple[str, str]:
    """Return (architecture, raw_control_stanza) using `dpkg-deb -f`."""
    dpkg_deb = shutil.which("dpkg-deb")
    if not dpkg_deb:
        raise RuntimeError("`dpkg-deb` not found in PATH")
    proc = subprocess.run(
        [dpkg_deb, "-f", str(deb_path)],
        capture_output=True,
        text=True,
        check=True,
    )
    arch = ""
    for line in proc.stdout.splitlines():
        if line.startswith("Architecture:"):
            arch = line.split(":", 1)[1].strip()
            break
    if not arch:
        raise ValueError(f"Could not determine Architecture from {deb_path}")
    return arch, proc.stdout.strip()


def render_apt_sources_file(base_url: str) -> str:
    """Render a DEB822 `/etc/apt/sources.list.d/antigravity.sources` snippet."""
    base = base_url.rstrip("/")
    return f"""Types: deb
URIs: {base}/deb
Suites: stable
Components: main
Signed-By: /usr/share/keyrings/linux-antigravity.gpg
"""


def build_deb_repository(
    deb_files: list[Path],
    repo_root: Path,
    *,
    suite: str = "stable",
    component: str = "main",
    gpg_key_id: Optional[str] = None,
    gpg_homedir: Optional[Path] = None,
    gpg_passphrase: Optional[str] = None,
) -> Path:
    """Build a standard APT repository layout under `repo_root` and return `Release` path."""
    pool_dir = repo_root / "pool" / component / "a" / "antigravity"
    pool_dir.mkdir(parents=True, exist_ok=True)

    stanzas_by_arch: dict[str, list[str]] = {}

    for src in sorted(deb_files):
        arch, control = _extract_deb_control(src)
        dst = pool_dir / src.name
        shutil.copy2(src, dst)
        rel_filename = dst.relative_to(repo_root).as_posix()
        hashes = _hashes_for_file(dst)
        stanza = "\n".join(
            [
                control,
                f"Filename: {rel_filename}",
                f"Size: {dst.stat().st_size}",
                f"MD5sum: {hashes['md5']}",
                f"SHA1: {hashes['sha1']}",
                f"SHA256: {hashes['sha256']}",
                f"SHA512: {hashes['sha512']}",
            ]
        )
        stanzas_by_arch.setdefault(arch, []).append(stanza)

    dist_dir = repo_root / "dists" / suite
    dist_dir.mkdir(parents=True, exist_ok=True)
    arches = sorted(stanzas_by_arch.keys())

    index_files: list[tuple[str, bytes]] = []
    for arch in arches:
        bin_dir = dist_dir / component / f"binary-{arch}"
        bin_dir.mkdir(parents=True, exist_ok=True)
        packages_text = ("\n\n".join(stanzas_by_arch[arch]) + "\n").encode("utf-8")
        packages_gz = gzip.compress(packages_text, compresslevel=6)

        (bin_dir / "Packages").write_bytes(packages_text)
        (bin_dir / "Packages.gz").write_bytes(packages_gz)

        index_files.append((f"{component}/binary-{arch}/Packages", packages_text))
        index_files.append((f"{component}/binary-{arch}/Packages.gz", packages_gz))

    now_rfc2822 = datetime.now(timezone.utc).strftime("%a, %d %b %Y %H:%M:%S +0000")
    release_lines = [
        "Origin: Linux Antigravity",
        "Label: Linux Antigravity",
        f"Suite: {suite}",
        f"Codename: {suite}",
        f"Date: {now_rfc2822}",
        f"Architectures: {' '.join(arches)}",
        f"Components: {component}",
        "Description: Community-maintained APT repository for Google Antigravity",
    ]

    for field_name, hash_key in (
        ("MD5Sum", "md5"),
        ("SHA1", "sha1"),
        ("SHA256", "sha256"),
        ("SHA512", "sha512"),
    ):
        release_lines.append(f"{field_name}:")
        for rel_path, content in index_files:
            digest = _hashes_for_bytes(content)[hash_key]
            release_lines.append(f" {digest} {len(content):16d} {rel_path}")

    release_path = dist_dir / "Release"
    release_path.write_text("\n".join(release_lines) + "\n", encoding="utf-8")

    if gpg_key_id:
        gpg_detach_sign(
            release_path,
            dist_dir / "Release.gpg",
            key_id=gpg_key_id,
            armor=True,
            gpg_homedir=gpg_homedir,
            passphrase=gpg_passphrase,
        )
        gpg_clearsign(
            release_path,
            dist_dir / "InRelease",
            key_id=gpg_key_id,
            gpg_homedir=gpg_homedir,
            passphrase=gpg_passphrase,
        )

    return release_path
