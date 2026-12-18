"""RPM repository metadata generator (`repodata/`) and GPG signing.

Uses `createrepo_c` when installed, with a standards-compliant pure-Python
fallback (reading RPM headers via `rpm -qp --qf`) so Fedora/RHEL/openSUSE
repository metadata can be generated and tested on any Linux host with `rpm`.
"""

from __future__ import annotations

import gzip
import hashlib
from pathlib import Path
import shutil
import subprocess
import time
from typing import Optional
import xml.etree.ElementTree as ET

from scripts.publishing.gpg_utils import gpg_detach_sign


def _sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as fp:
        while True:
            chunk = fp.read(1024 * 1024)
            if not chunk:
                break
            h.update(chunk)
    return h.hexdigest()


def _query_rpm_header(rpm_path: Path) -> dict[str, object]:
    """Query RPM metadata using `rpm -qp`."""
    rpm_bin = shutil.which("rpm")
    if not rpm_bin:
        raise RuntimeError("`rpm` binary not found in PATH")

    qf = (
        "%{NAME}\n%{EPOCH}\n%{VERSION}\n%{RELEASE}\n%{ARCH}\n"
        "%{SUMMARY}\n%{URL}\n%{LICENSE}\n%{SIZE}\n%{BUILDTIME}\n"
        "---DESC---\n%{DESCRIPTION}\n---REQS---\n[%{REQUIRENAME}\n]---FILES---\n[%{FILENAMES}\n]"
    )
    proc = subprocess.run(
        [rpm_bin, "-qp", "--qf", qf, str(rpm_path)],
        capture_output=True,
        text=True,
        check=True,
    )
    head_part, rest = proc.stdout.split("---DESC---\n", 1)
    desc_part, rest = rest.split("---REQS---\n", 1)
    req_part, files_part = rest.split("---FILES---\n", 1)

    lines = head_part.splitlines()
    epoch = "0" if lines[1] == "(none)" else lines[1]
    return {
        "name": lines[0],
        "epoch": epoch,
        "version": lines[2],
        "release": lines[3],
        "arch": lines[4],
        "summary": lines[5],
        "url": lines[6],
        "license": lines[7],
        "installed_size": int(lines[8]) if lines[8].isdigit() else 0,
        "buildtime": int(lines[9]) if lines[9].isdigit() else int(time.time()),
        "description": desc_part.strip(),
        "requires": [r for r in req_part.splitlines() if r and not r.startswith("rpmlib(")],
        "files": [f for f in files_part.splitlines() if f],
    }


def _generate_repodata_python(repo_dir: Path, rpm_files: list[Path]) -> Path:
    """Generate valid RPM `repodata/{repomd.xml,primary.xml.gz,filelists.xml.gz,other.xml.gz}`."""
    repodata_dir = repo_dir / "repodata"
    if repodata_dir.exists():
        shutil.rmtree(repodata_dir)
    repodata_dir.mkdir(parents=True, exist_ok=True)

    ns_common = "http://linux.duke.edu/metadata/common"
    ns_rpm = "http://linux.duke.edu/metadata/rpm"
    ns_fl = "http://linux.duke.edu/metadata/filelists"
    ns_other = "http://linux.duke.edu/metadata/other"
    ns_repo = "http://linux.duke.edu/metadata/repo"

    primary_root = ET.Element(
        "metadata",
        {"xmlns": ns_common, "xmlns:rpm": ns_rpm, "packages": str(len(rpm_files))},
    )
    fl_root = ET.Element("filelists", {"xmlns": ns_fl, "packages": str(len(rpm_files))})
    other_root = ET.Element("otherdata", {"xmlns": ns_other, "packages": str(len(rpm_files))})

    now = int(time.time())

    for rpm_path in sorted(rpm_files):
        meta = _query_rpm_header(rpm_path)
        pkg_sha = _sha256_file(rpm_path)
        pkg_size = rpm_path.stat().st_size
        rel_href = rpm_path.relative_to(repo_dir).as_posix()

        # primary.xml entry
        pkg_el = ET.SubElement(primary_root, "package", {"type": "rpm"})
        ET.SubElement(pkg_el, "name").text = str(meta["name"])
        ET.SubElement(pkg_el, "arch").text = str(meta["arch"])
        ET.SubElement(
            pkg_el,
            "version",
            {"epoch": str(meta["epoch"]), "ver": str(meta["version"]), "rel": str(meta["release"])},
        )
        ET.SubElement(pkg_el, "checksum", {"type": "sha256", "pkgid": "YES"}).text = pkg_sha
        ET.SubElement(pkg_el, "summary").text = str(meta["summary"])
        ET.SubElement(pkg_el, "description").text = str(meta["description"])
        ET.SubElement(pkg_el, "packager").text = "Linux Antigravity Contributors"
        ET.SubElement(pkg_el, "url").text = str(meta["url"])
        ET.SubElement(
            pkg_el,
            "time",
            {"file": str(int(rpm_path.stat().st_mtime)), "build": str(meta["buildtime"])},
        )
        ET.SubElement(
            pkg_el,
            "size",
            {
                "package": str(pkg_size),
                "installed": str(meta["installed_size"]),
                "archive": str(meta["installed_size"]),
            },
        )
        ET.SubElement(pkg_el, "location", {"href": rel_href})
        fmt_el = ET.SubElement(pkg_el, "format")
        ET.SubElement(fmt_el, "rpm:license").text = str(meta["license"])
        req_el = ET.SubElement(fmt_el, "rpm:requires")
        for req in meta["requires"]:  # type: ignore[union-attr]
            ET.SubElement(req_el, "rpm:entry", {"name": str(req)})

        # filelists.xml entry
        fl_pkg = ET.SubElement(
            fl_root,
            "package",
            {"pkgid": pkg_sha, "name": str(meta["name"]), "arch": str(meta["arch"])},
        )
        ET.SubElement(
            fl_pkg,
            "version",
            {"epoch": str(meta["epoch"]), "ver": str(meta["version"]), "rel": str(meta["release"])},
        )
        for fpath in meta["files"]:  # type: ignore[union-attr]
            ET.SubElement(fl_pkg, "file").text = str(fpath)

        # other.xml entry
        other_pkg = ET.SubElement(
            other_root,
            "package",
            {"pkgid": pkg_sha, "name": str(meta["name"]), "arch": str(meta["arch"])},
        )
        ET.SubElement(
            other_pkg,
            "version",
            {"epoch": str(meta["epoch"]), "ver": str(meta["version"]), "rel": str(meta["release"])},
        )

    repomd = ET.Element("repomd", {"xmlns": ns_repo})
    ET.SubElement(repomd, "revision").text = str(now)

    for kind, root_el in (
        ("primary", primary_root),
        ("filelists", fl_root),
        ("other", other_root),
    ):
        xml_bytes = b'<?xml version="1.0" encoding="UTF-8"?>\n' + ET.tostring(
            root_el, encoding="utf-8"
        )
        open_sha = _sha256_bytes(xml_bytes)
        gz_bytes = gzip.compress(xml_bytes, compresslevel=6, mtime=now)
        gz_sha = _sha256_bytes(gz_bytes)
        gz_name = f"{gz_sha}-{kind}.xml.gz"
        (repodata_dir / gz_name).write_bytes(gz_bytes)

        data_el = ET.SubElement(repomd, "data", {"type": kind})
        ET.SubElement(data_el, "checksum", {"type": "sha256"}).text = gz_sha
        ET.SubElement(data_el, "open-checksum", {"type": "sha256"}).text = open_sha
        ET.SubElement(data_el, "location", {"href": f"repodata/{gz_name}"})
        ET.SubElement(data_el, "timestamp").text = str(now)
        ET.SubElement(data_el, "size").text = str(len(gz_bytes))
        ET.SubElement(data_el, "open-size").text = str(len(xml_bytes))

    repomd_bytes = b'<?xml version="1.0" encoding="UTF-8"?>\n' + ET.tostring(
        repomd, encoding="utf-8"
    )
    repomd_path = repodata_dir / "repomd.xml"
    repomd_path.write_bytes(repomd_bytes)
    return repomd_path


def render_yum_repo_file(base_url: str, gpg_key_url: str) -> str:
    """Render an `/etc/yum.repos.d/antigravity.repo` configuration snippet."""
    base = base_url.rstrip("/")
    return f"""[linux-antigravity]
name=Linux Antigravity (Community Repository)
baseurl={base}/rpm/$basearch/
enabled=1
gpgcheck=1
repo_gpgcheck=1
gpgkey={gpg_key_url}
metadata_expire=6h
"""


def build_rpm_repository(
    rpm_files: list[Path],
    repo_root: Path,
    *,
    gpg_key_id: Optional[str] = None,
    gpg_homedir: Optional[Path] = None,
    gpg_passphrase: Optional[str] = None,
) -> dict[str, Path]:
    """Build per-architecture RPM repositories under `repo_root/<arch>/`."""
    by_arch: dict[str, list[Path]] = {}
    for rpm_path in rpm_files:
        meta = _query_rpm_header(rpm_path)
        arch = str(meta["arch"])
        by_arch.setdefault(arch, []).append(rpm_path)

    createrepo = shutil.which("createrepo_c")
    repomd_paths: dict[str, Path] = {}

    for arch, arch_rpms in sorted(by_arch.items()):
        arch_dir = repo_root / arch
        pkg_dir = arch_dir / "packages"
        pkg_dir.mkdir(parents=True, exist_ok=True)
        copied: list[Path] = []
        for src in arch_rpms:
            dst = pkg_dir / src.name
            shutil.copy2(src, dst)
            copied.append(dst)

        if createrepo:
            proc = subprocess.run(
                [createrepo, "--checksum", "sha256", str(arch_dir)],
                capture_output=True,
                text=True,
                check=False,
            )
            if proc.returncode != 0:
                raise RuntimeError(f"createrepo_c failed: {proc.stderr}")
            repomd = arch_dir / "repodata" / "repomd.xml"
        else:
            repomd = _generate_repodata_python(arch_dir, copied)

        if gpg_key_id:
            gpg_detach_sign(
                repomd,
                repomd.with_suffix(".xml.asc"),
                key_id=gpg_key_id,
                armor=True,
                gpg_homedir=gpg_homedir,
                passphrase=gpg_passphrase,
            )
        repomd_paths[arch] = repomd

    return repomd_paths
