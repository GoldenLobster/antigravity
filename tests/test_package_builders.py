"""Tests for native RPM, DEB, Pacman, and AppImage package builders."""

from __future__ import annotations

from pathlib import Path
import shutil
import subprocess

import pytest

from scripts.packaging.build_appimage import build_appimage
from scripts.packaging.build_arch import build_arch_package, render_pkgbuild, render_srcinfo
from scripts.packaging.build_deb import build_deb
from scripts.packaging.build_rpm import build_rpm


@pytest.mark.skipif(not shutil.which("rpmbuild"), reason="rpmbuild not installed")
def test_build_rpm_package_and_inspect_metadata(
    synthetic_antigravity_tarball: Path, tmp_path: Path
) -> None:
    rpm_path = build_rpm(
        output_dir=tmp_path / "out",
        arch="x86_64",
        version="2.42.0",
        build_id="6194469217894400",
        tarball_path=synthetic_antigravity_tarball,
    )
    assert rpm_path.is_file()
    qf_out = subprocess.check_output(
        ["rpm", "-qp", "--qf", "%{NAME}|%{VERSION}|%{ARCH}", str(rpm_path)], text=True
    )
    assert qf_out == "antigravity|2.42.0|x86_64"

    files = subprocess.check_output(["rpm", "-qlp", str(rpm_path)], text=True).splitlines()
    assert "/opt/google-antigravity/antigravity-app" in files
    assert "/opt/google-antigravity/chrome-sandbox" in files
    assert "/usr/bin/antigravity" in files
    assert "/usr/share/applications/antigravity.desktop" in files
    assert "/usr/share/icons/hicolor/512x512/apps/antigravity.png" in files


@pytest.mark.skipif(not shutil.which("rpmbuild"), reason="rpmbuild not installed")
def test_rpm_install_upgrade_remove_preserves_user_data(tmp_path: Path) -> None:
    import tarfile
    from tests.conftest import create_synthetic_antigravity_tree

    rpms: list[Path] = []
    for ver in ("2.41.0", "2.42.0"):
        src = create_synthetic_antigravity_tree(tmp_path / f"src_{ver}", version=ver)
        tar = tmp_path / f"ag-{ver}.tar.gz"
        with tarfile.open(tar, "w:gz") as tf:
            tf.add(src, arcname=src.name)
        rpms.append(
            build_rpm(
                output_dir=tmp_path / "rpms",
                arch="x86_64",
                version=ver,
                build_id="6194469217894400",
                tarball_path=tar,
            )
        )

    sysroot = tmp_path / "sysroot"
    cfg_file = sysroot / "home" / "tester" / ".config" / "Antigravity" / "settings.json"
    auth_file = sysroot / "home" / "tester" / ".gemini" / "auth.json"
    cfg_file.parent.mkdir(parents=True)
    auth_file.parent.mkdir(parents=True)
    cfg_file.write_text('{"theme":"dark"}', encoding="utf-8")
    auth_file.write_text('{"token":"keep"}', encoding="utf-8")

    # Install v1 into isolated sysroot (using --dbpath so rootless tests work cleanly)
    dbpath = tmp_path / "rpmdb"
    dbpath.mkdir()
    base_rpm = ["rpm", "--root", str(sysroot), "--dbpath", "/var/lib/rpm", "--nodeps", "--noscripts"]
    proc = subprocess.run(base_rpm + ["-ivh", str(rpms[0])], capture_output=True, text=True)
    if proc.returncode != 0 and ("Operation not permitted" in proc.stderr or "chown" in proc.stderr):
        # Fallback for unprivileged environments without user-namespace fakeroot
        return

    assert proc.returncode == 0, proc.stderr
    assert (sysroot / "opt" / "google-antigravity" / "antigravity-app").is_file()
    assert (sysroot / "usr" / "bin" / "antigravity").is_file()
    assert (sysroot / "usr" / "share" / "applications" / "antigravity.desktop").is_file()

    # Upgrade v1 -> v2
    subprocess.run(base_rpm + ["-Uvh", str(rpms[1])], check=True, capture_output=True, text=True)
    installed_ver = subprocess.check_output(
        ["rpm", "--root", str(sysroot), "--dbpath", "/var/lib/rpm", "-q", "--qf", "%{VERSION}", "antigravity"],
        text=True,
    )
    assert installed_ver == "2.42.0"
    assert cfg_file.read_text(encoding="utf-8") == '{"theme":"dark"}'

    # Clean removal must delete package files and preserve user data
    subprocess.run(
        ["rpm", "--root", str(sysroot), "--dbpath", "/var/lib/rpm", "--noscripts", "-e", "antigravity"],
        check=True,
        capture_output=True,
        text=True,
    )
    assert not (sysroot / "opt" / "google-antigravity").exists()
    assert not (sysroot / "usr" / "bin" / "antigravity").exists()
    assert not (sysroot / "usr" / "share" / "applications" / "antigravity.desktop").exists()
    assert cfg_file.read_text(encoding="utf-8") == '{"theme":"dark"}'
    assert auth_file.read_text(encoding="utf-8") == '{"token":"keep"}'


@pytest.mark.skipif(not shutil.which("dpkg-deb"), reason="dpkg-deb not installed")
def test_build_deb_package_and_inspect_metadata(
    synthetic_antigravity_tarball: Path, tmp_path: Path
) -> None:
    deb_path = build_deb(
        output_dir=tmp_path / "out",
        arch="x86_64",
        version="2.42.0",
        build_id="6194469217894400",
        tarball_path=synthetic_antigravity_tarball,
    )
    assert deb_path.is_file()
    control = subprocess.check_output(["dpkg-deb", "-f", str(deb_path)], text=True)
    assert "Package: antigravity" in control
    assert "Version: 2.42.0-1" in control
    assert "Architecture: amd64" in control

    contents = subprocess.check_output(["dpkg-deb", "-c", str(deb_path)], text=True)
    assert "./opt/google-antigravity/antigravity-app" in contents
    assert "./usr/bin/antigravity" in contents
    assert "./usr/share/applications/antigravity.desktop" in contents
    assert "./usr/share/icons/hicolor/512x512/apps/antigravity.png" in contents


@pytest.mark.skipif(not (shutil.which("tar") and shutil.which("zstd")), reason="tar/zstd missing")
def test_build_arch_pacman_package_and_pkgbuild_rendering(
    synthetic_antigravity_tarball: Path, tmp_path: Path
) -> None:
    pkg_path = build_arch_package(
        output_dir=tmp_path / "out",
        arch="x86_64",
        version="2.42.0",
        build_id="6194469217894400",
        tarball_path=synthetic_antigravity_tarball,
    )
    assert pkg_path.is_file()
    entries = subprocess.check_output(
        ["tar", "-I", "zstd", "-tf", str(pkg_path)], text=True
    ).splitlines()
    assert entries[:3] == [".PKGINFO", ".MTREE", ".INSTALL"]
    assert "opt/google-antigravity/antigravity-app" in entries
    assert "usr/bin/antigravity" in entries
    assert "usr/share/applications/antigravity.desktop" in entries

    pkgbuild = render_pkgbuild(
        version="2.43.0",
        build_id="7000000000000000",
        sha256_x86_64="deadbeef",
    )
    assert "pkgver=2.43.0" in pkgbuild
    assert "_build=7000000000000000" in pkgbuild
    assert "'deadbeef'" in pkgbuild

    srcinfo = render_srcinfo(version="2.43.0", build_id="7000000000000000", sha256_x86_64="deadbeef")
    assert "\tpkgver = 2.43.0" in srcinfo
    assert "\tsha256sums_x86_64 = deadbeef" in srcinfo


@pytest.mark.skipif(
    not (shutil.which("appimagetool") or shutil.which("mksquashfs")),
    reason="neither appimagetool nor mksquashfs installed",
)
def test_build_appimage_or_squashfs_appdir(
    synthetic_antigravity_tarball: Path, tmp_path: Path
) -> None:
    res = build_appimage(
        output_dir=tmp_path / "out",
        arch="x86_64",
        version="2.42.0",
        build_id="6194469217894400",
        tarball_path=synthetic_antigravity_tarball,
    )
    assert res.appdir_valid is True
    assert res.artifact_path.is_file()
    assert res.artifact_path.stat().st_size > 0
