"""RPM repository metadata generator (`repodata/`) and GPG signing.

Supports two hosting layouts:
1. Local/all-in-one repository (`package_base_url=None`): `.rpm` files live
   under `<repo_root>/<arch>/packages/` alongside `repodata/`.
2. External asset hosting (`package_base_url="https://github.com/.../releases/download/<tag>/"`):
   Uses standard RPM `primary.xml` `<location xml:base="..." href="..."/>` so
   large `.rpm` binaries are served directly from GitHub Releases while only
   tiny `repodata/` files (~20 KB) are deployed to GitHub Pages.

When GPG signing is enabled, `.rpm` files are signed with `rpmsign --addsign`
BEFORE generating `repodata/` (so SHA-256 and package sizes reflect the signed
RPM bytes), and `repodata/repomd.xml` is detached-signed as `repomd.xml.asc`.
"""

from __future__ import annotations

import gzip
import hashlib
from pathlib import Path
import shutil
import subprocess
import tempfile
import time
from typing import Optional
import xml.etree.ElementTree as ET

from scripts.publishing.gpg_utils import gpg_detach_sign, rpm_sign_package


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


def _generate_repodata_python(
    repo_dir: Path,
    rpm_files: list[Path],
    *,
    package_base_url: Optional[str] = None,
) -> Path:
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
    xml_base = package_base_url.rstrip("/") + "/" if package_base_url else None

    for rpm_path in sorted(rpm_files):
        meta = _query_rpm_header(rpm_path)
        pkg_sha = _sha256_file(rpm_path)
        pkg_size = rpm_path.stat().st_size

        if xml_base:
            location_attrs = {"xml:base": xml_base, "href": rpm_path.name}
        else:
            location_attrs = {"href": rpm_path.relative_to(repo_dir).as_posix()}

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
        ET.SubElement(pkg_el, "location", location_attrs)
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
    package_base_url: Optional[str] = None,
    signed_rpms_out_dir: Optional[Path] = None,
    require_rpm_signing: bool = False,
) -> dict[str, Path]:
    """Build per-architecture RPM repositories under `repo_root/<arch>/`.

    When `package_base_url` is set (e.g. a GitHub Release download URL),
    `.rpm` files are NOT kept under `repo_root/<arch>/`; instead `primary.xml.gz`
    references them via `xml:base` and any signed `.rpm` copies are written into
    `signed_rpms_out_dir` for upload to GitHub Releases.
    """
    by_arch: dict[str, list[Path]] = {}
    for rpm_path in rpm_files:
        meta = _query_rpm_header(rpm_path)
        arch = str(meta["arch"])
        by_arch.setdefault(arch, []).append(rpm_path)

    createrepo = shutil.which("createrepo_c")
    rpmsign_available = bool(shutil.which("rpmsign"))
    if gpg_key_id and require_rpm_signing and not rpmsign_available:
        raise RuntimeError(
            "`rpmsign` is required to sign RPM packages for gpgcheck=1, but was not found in PATH."
        )

    repomd_paths: dict[str, Path] = {}
    if signed_rpms_out_dir is not None:
        signed_rpms_out_dir.mkdir(parents=True, exist_ok=True)

    for arch, arch_rpms in sorted(by_arch.items()):
        arch_dir = repo_root / arch
        arch_dir.mkdir(parents=True, exist_ok=True)

        with tempfile.TemporaryDirectory(prefix=f"ag-rpmrepo-{arch}-") as tmp_str:
            tmp_work = Path(tmp_str)
            if package_base_url:
                scan_dir = tmp_work
                rpm_dest_dir = tmp_work
            else:
                scan_dir = arch_dir
                rpm_dest_dir = arch_dir / "packages"
                rpm_dest_dir.mkdir(parents=True, exist_ok=True)

            staged_rpms: list[Path] = []
            for src in arch_rpms:
                dst = rpm_dest_dir / src.name
                shutil.copy2(src, dst)
                if gpg_key_id and rpmsign_available:
                    rpm_sign_package(
                        dst,
                        key_id=gpg_key_id,
                        gpg_homedir=gpg_homedir,
                        passphrase=gpg_passphrase,
                    )
                if signed_rpms_out_dir is not None:
                    shutil.copy2(dst, signed_rpms_out_dir / dst.name)
                staged_rpms.append(dst)

            if createrepo:
                cmd = [createrepo, "--checksum", "sha256"]
                if package_base_url:
                    cmd.extend(["--baseurl", package_base_url.rstrip("/") + "/"])
                cmd.append(str(scan_dir))
                proc = subprocess.run(cmd, capture_output=True, text=True, check=False)
                if proc.returncode != 0:
                    raise RuntimeError(f"createrepo_c failed: {proc.stderr}")
                if package_base_url:
                    dest_repodata = arch_dir / "repodata"
                    if dest_repodata.exists():
                        shutil.rmtree(dest_repodata)
                    shutil.copytree(scan_dir / "repodata", dest_repodata)
                repomd = arch_dir / "repodata" / "repomd.xml"
            else:
                repomd = _generate_repodata_python(
                    arch_dir,
                    staged_rpms,
                    package_base_url=package_base_url,
                )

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
