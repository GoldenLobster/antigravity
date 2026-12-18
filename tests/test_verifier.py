"""Tests for archive integrity verification, CRC32C, and URL provenance checks."""

from __future__ import annotations

import base64
import hashlib
from pathlib import Path

import pytest

from scripts.upstream.verifier import (
    VerificationError,
    crc32c_to_b64,
    crc32c_update,
    parse_x_goog_hash,
    validate_official_archive_url,
    verify_archive,
)


def test_rfc3720_crc32c_vector() -> None:
    crc = crc32c_update(b"123456789")
    assert crc == 0xE3069283
    assert crc32c_to_b64(crc) == base64.b64encode(bytes.fromhex("e3069283")).decode("ascii")


def test_parse_x_goog_hash_header() -> None:
    parsed = parse_x_goog_hash(["crc32c=9VkrMg==, md5=abcd=="])
    assert parsed["crc32c"] == "9VkrMg=="
    assert parsed["md5"] == "abcd=="


def test_validate_official_archive_url_enforces_https_and_bucket() -> None:
    validate_official_archive_url(
        "https://storage.googleapis.com/antigravity-public/antigravity-hub/2.42.0-6194469217894400/linux-x64/Antigravity.tar.gz"
    )
    with pytest.raises(ValueError, match="non-HTTPS"):
        validate_official_archive_url(
            "http://storage.googleapis.com/antigravity-public/antigravity-hub/2.42.0-1/linux-x64/Antigravity.tar.gz"
        )
    with pytest.raises(ValueError, match="non-allowlisted host"):
        validate_official_archive_url("https://example.com/antigravity-public/antigravity-hub/x.tar.gz")
    with pytest.raises(ValueError, match="outside official Antigravity bucket"):
        validate_official_archive_url("https://storage.googleapis.com/other-bucket/file.tar.gz")


def test_verify_archive_auth_levels_and_mismatch(tmp_path: Path) -> None:
    sample = tmp_path / "sample.bin"
    payload = b"hello google antigravity linux packaging"
    sample.write_bytes(payload)

    sha512_b64 = base64.b64encode(hashlib.sha512(payload).digest()).decode("ascii")
    crc_b64 = crc32c_to_b64(crc32c_update(payload))

    res_manifest = verify_archive(sample, expected_size=len(payload), expected_sha512_b64=sha512_b64)
    assert res_manifest.upstream_auth_level == "manifest_sha512"
    assert res_manifest.verified_sha512 is True

    res_gcs = verify_archive(sample, expected_size=len(payload), expected_crc32c_b64=crc_b64)
    assert res_gcs.upstream_auth_level == "transport_and_gcs_crc32c"
    assert res_gcs.verified_crc32c is True

    res_unverified = verify_archive(sample)
    assert res_unverified.upstream_auth_level == "unverified"

    with pytest.raises(VerificationError, match="CRC32C mismatch"):
        verify_archive(sample, expected_crc32c_b64="AAAAAA==")

    with pytest.raises(VerificationError, match="Size mismatch"):
        verify_archive(sample, expected_size=len(payload) + 1)
