"""Tests for native RPM, APT, and Pacman repository generation, GPG signing, and atomic publishing."""

from __future__ import annotations

from pathlib import Path
import shutil

import pytest

from scripts.packaging.build_arch import build_arch_package
from scripts.packaging.build_deb import build_deb
from scripts.packaging.build_rpm import build_rpm
from scripts.publishing.gpg_utils import generate_ephemeral_test_key, gpg_verify
from scripts.publishing.publish_repositories import publish_repositories


def test_redistribution_guard_blocks_by_default(tmp_path: Path) -> None:
    with pytest.raises(PermissionError, match="ALLOW_BINARY_REDISTRIBUTION"):
        publish_repositories(
            artifacts_dir=tmp_path,
            output_dir=tmp_path / "pub",
            base_url="https://example.org/repo",
            version="2.42.0",
            build_id="6194469217894400",
            allow_binary_redistribution=False,
        )


@pytest.mark.skipif(
    not (shutil.which("rpmbuild") and shutil.which("dpkg-deb") and shutil.which("gpg")),
    reason="rpmbuild, dpkg-deb, and gpg required",
)
def test_signed_multi_format_repository_and_atomic_swap(
    synthetic_antigravity_tarball: Path, tmp_path: Path
) -> None:
    artifacts = tmp_path / "artifacts"
    build_rpm(
        output_dir=artifacts / "rpm",
        arch="x86_64",
        version="2.42.0",
        build_id="6194469217894400",
        tarball_path=synthetic_antigravity_tarball,
    )
    build_deb(
        output_dir=artifacts / "deb",
        arch="x86_64",
        version="2.42.0",
        build_id="6194469217894400",
        tarball_path=synthetic_antigravity_tarball,
    )
    build_arch_package(
        output_dir=artifacts / "arch",
        arch="x86_64",
        version="2.42.0",
        build_id="6194469217894400",
        tarball_path=synthetic_antigravity_tarball,
    )

    gpg_home = tmp_path / "gpghome"
    key_id = generate_ephemeral_test_key(gpg_home)

    pub_dir = tmp_path / "published_repo"
    manifest = publish_repositories(
        artifacts_dir=artifacts,
        output_dir=pub_dir,
        base_url="https://linux-antigravity.example.org/repo",
        version="2.42.0",
        build_id="6194469217894400",
        allow_binary_redistribution=True,
        gpg_key_id=key_id,
        gpg_homedir=gpg_home,
    )

    assert manifest["signed"] is True
    assert (pub_dir / "gpg-key.asc").is_file()
    assert (pub_dir / "gpg-key.gpg").is_file()
    assert (pub_dir / "antigravity.repo").is_file()
    assert (pub_dir / "antigravity.sources").is_file()
    assert (pub_dir / "pacman.conf.snippet").is_file()

    # Verify RPM repodata + GPG signature
    repomd = pub_dir / "rpm" / "x86_64" / "repodata" / "repomd.xml"
    assert repomd.is_file()
    assert gpg_verify(repomd.with_suffix(".xml.asc"), repomd, gpg_homedir=gpg_home)

    # Verify APT InRelease + Release.gpg
    apt_release = pub_dir / "deb" / "dists" / "stable" / "Release"
    assert apt_release.is_file()
    assert gpg_verify(apt_release.with_name("InRelease"), gpg_homedir=gpg_home)
    assert gpg_verify(apt_release.with_name("Release.gpg"), apt_release, gpg_homedir=gpg_home)

    # Verify Pacman db + db.sig + pkg.sig
    pacman_db = pub_dir / "arch" / "x86_64" / "linux-antigravity.db"
    assert pacman_db.is_file()
    assert gpg_verify(pacman_db.with_name("linux-antigravity.db.sig"), pacman_db, gpg_homedir=gpg_home)

    # Verify atomic protection: failed publish with empty dir does NOT destroy existing published_repo
    empty_dir = tmp_path / "empty_artifacts"
    empty_dir.mkdir()
    with pytest.raises(ValueError, match="No .rpm, .deb, or .pkg.tar.zst"):
        publish_repositories(
            artifacts_dir=empty_dir,
            output_dir=pub_dir,
            base_url="https://linux-antigravity.example.org/repo",
            version="2.43.0",
            build_id="7000000000000000",
            allow_binary_redistribution=True,
            gpg_key_id=key_id,
            gpg_homedir=gpg_home,
        )
    assert (pub_dir / "repository-manifest.json").is_file()
    assert repomd.is_file()


@pytest.mark.skipif(
    not (shutil.which("rpmbuild") and shutil.which("gpg")),
    reason="rpmbuild and gpg required",
)
def test_github_releases_xml_base_rpm_repo_omits_binaries_from_pages_tree(
    synthetic_antigravity_tarball: Path, tmp_path: Path
) -> None:
    import gzip

    artifacts = tmp_path / "artifacts"
    built_rpm = build_rpm(
        output_dir=artifacts / "rpm",
        arch="x86_64",
        version="2.42.0",
        build_id="6194469217894400",
        tarball_path=synthetic_antigravity_tarball,
    )

    gpg_home = tmp_path / "gpg"
    key_id = generate_ephemeral_test_key(gpg_home)
    pages_repo = tmp_path / "pages_repo"
    signed_rpms = tmp_path / "signed_rpms"
    release_base = "https://github.com/example/linux-antigravity/releases/download/v2.42.0-6194469217894400/"

    manifest = publish_repositories(
        artifacts_dir=artifacts,
        output_dir=pages_repo,
        base_url="https://example.github.io/linux-antigravity/repo",
        version="2.42.0",
        build_id="6194469217894400",
        allow_binary_redistribution=True,
        gpg_key_id=key_id,
        gpg_homedir=gpg_home,
        formats=("rpm",),
        rpm_package_base_url=release_base,
        signed_rpms_out_dir=signed_rpms,
    )

    # Zero .rpm binaries inside the Pages repo tree
    assert list(pages_repo.rglob("*.rpm")) == []
    # Signed .rpm exists in external release upload folder
    assert (signed_rpms / built_rpm.name).is_file()
    assert manifest["formats"]["rpm"]["package_base_url"] == release_base

    # Verify primary.xml.gz embeds xml:base pointing to GitHub Releases
    primaries = list((pages_repo / "rpm" / "x86_64" / "repodata").glob("*-primary.xml.gz"))
    assert len(primaries) == 1
    primary_xml = gzip.decompress(primaries[0].read_bytes()).decode("utf-8")
    assert f'xml:base="{release_base}"' in primary_xml
    assert f'href="{built_rpm.name}"' in primary_xml

    # Verify repomd.xml.asc signature and antigravity.repo config
    repomd = pages_repo / "rpm" / "x86_64" / "repodata" / "repomd.xml"
    assert gpg_verify(repomd.with_suffix(".xml.asc"), repomd, gpg_homedir=gpg_home)
    repo_cfg = (pages_repo / "antigravity.repo").read_text(encoding="utf-8")
    assert "baseurl=https://example.github.io/linux-antigravity/repo/rpm/$basearch/" in repo_cfg
    assert "gpgcheck=1" in repo_cfg
    assert "repo_gpgcheck=1" in repo_cfg
    assert "gpgkey=https://example.github.io/linux-antigravity/repo/gpg-key.asc" in repo_cfg

