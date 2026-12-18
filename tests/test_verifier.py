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
    # Incremental multi-chunk update must produce identical result
    inc = crc32c_update(b"56789", crc32c_update(b"1234", 0))
    assert inc == 0xE3069283


def test_load_fast_crc32c_uses_google_crc32c_extend_order() -> None:
    import sys
    import types
    import scripts.upstream.verifier as verifier

    # Simulate google_crc32c where value() takes 1 arg and extend(crc, data) takes 2 args
    fake_mod = types.ModuleType("google_crc32c")

    def fake_value(data: bytes) -> int:
        return verifier._CRC32C_TABLE[0]  # wrong if called with 2 args -> TypeError

    def fake_extend(crc: int, data: bytes) -> int:
        # Delegate to pure-Python reference
        saved = verifier._FAST_CRC32C
        verifier._FAST_CRC32C = None
        try:
            return verifier.crc32c_update(data, crc)
        finally:
            verifier._FAST_CRC32C = saved

    fake_mod.value = fake_value  # type: ignore[attr-defined]
    fake_mod.extend = fake_extend  # type: ignore[attr-defined]

    prev = sys.modules.get("google_crc32c")
    sys.modules["google_crc32c"] = fake_mod
    try:
        fn = verifier._load_fast_crc32c()
        assert fn is not None
        assert fn(b"56789", fn(b"1234", 0)) == 0xE3069283
    finally:
        if prev is None:
            sys.modules.pop("google_crc32c", None)
        else:
            sys.modules["google_crc32c"] = prev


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
