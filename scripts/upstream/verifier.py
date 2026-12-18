"""Archive integrity and provenance verification.

Google currently distributes Linux `.tar.gz` archives on Google Cloud Storage
(`storage.googleapis.com/antigravity-public/antigravity-hub/...`) without
separate `.sha256`, `.sha512`, or PGP `.asc` signature files. However:

1. Google Cloud Storage serves `x-goog-hash: crc32c=<base64>` and exact
   `Content-Length` over HTTPS on every object.
2. Google's official updater YAML manifest (`latest-x64-linux.yml`) publishes
   an authoritative Base64 SHA-512 digest and exact byte size for
   `linux-x64/Antigravity.AppImage`.

This module computes SHA-256, SHA-512, and CRC32C (Castagnoli), validates all
available upstream integrity fields, and explicitly classifies the verification
level so unverified archives are never silently treated as cryptographically
authenticated.
"""

from __future__ import annotations

import base64
from dataclasses import dataclass, asdict
import hashlib
from pathlib import Path
import struct
from typing import Dict, Iterable, Optional
from urllib.parse import urlparse

ALLOWED_UPSTREAM_HOSTS = frozenset(
    {
        "storage.googleapis.com",
        "antigravity-hub-auto-updater-974169037036.us-central1.run.app",
        "antigravity.google",
    }
)
ALLOWED_ARCHIVE_PATH_PREFIX = "/antigravity-public/antigravity-hub/"

_CRC32C_POLY = 0x82F63B78  # Reversed Castagnoli polynomial


def _build_crc32c_table() -> tuple[int, ...]:
    table = []
    for i in range(256):
        crc = i
        for _ in range(8):
            if crc & 1:
                crc = (crc >> 1) ^ _CRC32C_POLY
            else:
                crc >>= 1
        table.append(crc)
    return tuple(table)


_CRC32C_TABLE = _build_crc32c_table()


def _load_fast_crc32c():
    """Use C-accelerated `google_crc32c` or `crc32c` if installed and self-test passes."""
    candidates = []
    try:
        import google_crc32c  # type: ignore

        # google_crc32c.extend takes (crc, chunk), whereas value() takes only (chunk)
        candidates.append(lambda data, init=0: int(google_crc32c.extend(init, data)))
    except ImportError:
        pass
    try:
        import crc32c  # type: ignore

        candidates.append(lambda data, init=0: int(crc32c.crc32c(data, init)))
    except ImportError:
        pass

    for fn in candidates:
        try:
            # Verify incremental RFC 3720 vector ("1234" + "56789" -> 0xE3069283)
            if fn(b"56789", fn(b"1234", 0)) == 0xE3069283:
                return fn
        except Exception:
            continue
    return None


_FAST_CRC32C = _load_fast_crc32c()


def crc32c_update(data: bytes, crc: int = 0) -> int:
    """Update a running Castagnoli CRC32C checksum."""
    if _FAST_CRC32C is not None:
        return _FAST_CRC32C(data, crc)
    table = _CRC32C_TABLE
    c = crc ^ 0xFFFFFFFF
    for byte in data:
        c = table[(c ^ byte) & 0xFF] ^ (c >> 8)
    return c ^ 0xFFFFFFFF


def crc32c_to_b64(crc: int) -> str:
    """Encode a 32-bit CRC32C integer into GCS big-endian Base64 format."""
    return base64.b64encode(struct.pack(">I", crc & 0xFFFFFFFF)).decode("ascii")


def parse_x_goog_hash(header_values: Iterable[str] | str | None) -> Dict[str, str]:
    """Parse one or more `x-goog-hash` HTTP headers into `{'crc32c': ..., 'md5': ...}`."""
    result: Dict[str, str] = {}
    if not header_values:
        return result
    values = [header_values] if isinstance(header_values, str) else list(header_values)
    for raw in values:
        for part in raw.split(","):
            item = part.strip()
            if "=" in item:
                k, v = item.split("=", 1)
                result[k.strip().lower()] = v.strip()
    return result


def validate_official_archive_url(url: str) -> None:
    """Enforce HTTPS-only downloads from allowlisted Google Antigravity GCS paths."""
    parsed = urlparse(url)
    if parsed.scheme != "https":
        raise ValueError(f"Refusing non-HTTPS archive URL: {url!r}")
    if parsed.hostname != "storage.googleapis.com":
        raise ValueError(
            f"Refusing archive URL from non-allowlisted host {parsed.hostname!r}: {url!r}"
        )
    if not parsed.path.startswith(ALLOWED_ARCHIVE_PATH_PREFIX):
        raise ValueError(
            f"Refusing GCS path outside official Antigravity bucket prefix: {parsed.path!r}"
        )
    if ".." in parsed.path.split("/"):
        raise ValueError(f"Path traversal segment in URL: {url!r}")


class VerificationError(ValueError):
    """Raised when an archive fails size, checksum, or provenance validation."""


@dataclass(frozen=True)
class VerificationResult:
    """Detailed verification report for a downloaded upstream file."""

    path: str
    size_bytes: int
    sha256: str
    sha512_hex: str
    sha512_b64: str
    crc32c_b64: str
    md5_b64: str
    verified_size: bool
    verified_crc32c: bool
    verified_sha256: bool
    verified_sha512: bool
    upstream_auth_level: str
    notes: str

    def to_dict(self) -> Dict[str, object]:
        return asdict(self)


def compute_file_digests(file_path: Path, compute_crc32c: bool = True) -> Dict[str, object]:
    """Stream a file once and compute size, SHA-256, SHA-512, MD5, and optionally CRC32C."""
    h_sha256 = hashlib.sha256()
    h_sha512 = hashlib.sha512()
    h_md5 = hashlib.md5()
    crc = 0
    total = 0

    with open(file_path, "rb") as fp:
        while True:
            chunk = fp.read(1024 * 1024)
            if not chunk:
                break
            total += len(chunk)
            h_sha256.update(chunk)
            h_sha512.update(chunk)
            h_md5.update(chunk)
            if compute_crc32c:
                crc = crc32c_update(chunk, crc)

    return {
        "size_bytes": total,
        "sha256": h_sha256.hexdigest(),
        "sha512_hex": h_sha512.hexdigest(),
        "sha512_b64": base64.b64encode(h_sha512.digest()).decode("ascii"),
        "md5_b64": base64.b64encode(h_md5.digest()).decode("ascii"),
        "crc32c_b64": crc32c_to_b64(crc) if compute_crc32c else "",
    }


def verify_archive(
    file_path: Path,
    *,
    expected_size: Optional[int] = None,
    expected_crc32c_b64: Optional[str] = None,
    expected_sha256: Optional[str] = None,
    expected_sha512_b64: Optional[str] = None,
    expected_sha512_hex: Optional[str] = None,
    compute_crc32c: Optional[bool] = None,
) -> VerificationResult:
    """Verify a downloaded archive against all available upstream integrity metadata."""
    if not file_path.is_file():
        raise VerificationError(f"Archive does not exist: {file_path}")

    need_crc = bool(expected_crc32c_b64) if compute_crc32c is None else compute_crc32c
    digests = compute_file_digests(file_path, compute_crc32c=need_crc)

    size_bytes = int(digests["size_bytes"])
    sha256 = str(digests["sha256"])
    sha512_hex = str(digests["sha512_hex"])
    sha512_b64 = str(digests["sha512_b64"])
    md5_b64 = str(digests["md5_b64"])
    crc32c_b64 = str(digests["crc32c_b64"])

    if size_bytes == 0:
        raise VerificationError(f"Downloaded archive is empty: {file_path}")

    verified_size = False
    if expected_size is not None:
        if size_bytes != expected_size:
            raise VerificationError(
                f"Size mismatch for {file_path.name}: expected {expected_size} bytes, got {size_bytes}"
            )
        verified_size = True

    verified_crc32c = False
    if expected_crc32c_b64:
        if crc32c_b64 != expected_crc32c_b64:
            raise VerificationError(
                f"GCS CRC32C mismatch for {file_path.name}: "
                f"expected {expected_crc32c_b64}, got {crc32c_b64}"
            )
        verified_crc32c = True

    verified_sha256 = False
    if expected_sha256:
        if sha256.lower() != expected_sha256.lower():
            raise VerificationError(
                f"SHA-256 mismatch for {file_path.name}: "
                f"expected {expected_sha256}, got {sha256}"
            )
        verified_sha256 = True

    verified_sha512 = False
    if expected_sha512_b64:
        if sha512_b64 != expected_sha512_b64:
            raise VerificationError(
                f"SHA-512 (base64) mismatch for {file_path.name}: "
                f"expected {expected_sha512_b64}, got {sha512_b64}"
            )
        verified_sha512 = True
    if expected_sha512_hex:
        if sha512_hex.lower() != expected_sha512_hex.lower():
            raise VerificationError(
                f"SHA-512 (hex) mismatch for {file_path.name}: "
                f"expected {expected_sha512_hex}, got {sha512_hex}"
            )
        verified_sha512 = True

    if verified_sha512:
        auth_level = "manifest_sha512"
        notes = "Verified against official Google updater manifest SHA-512 digest over HTTPS."
    elif verified_sha256:
        auth_level = "pinned_sha256"
        notes = "Verified against pinned SHA-256 checksum."
    elif verified_crc32c:
        auth_level = "transport_and_gcs_crc32c"
        notes = (
            "Verified via HTTPS transport from official Google Cloud Storage bucket, "
            "Content-Length, and x-goog-hash CRC32C. Upstream does not publish detached "
            "cryptographic signatures or SHA-256/SHA-512 files for .tar.gz archives."
        )
    else:
        auth_level = "unverified"
        notes = (
            "No upstream cryptographic hash or GCS CRC32C was provided for comparison; "
            "local digests were computed for downstream package tracking only."
        )

    return VerificationResult(
        path=str(file_path),
        size_bytes=size_bytes,
        sha256=sha256,
        sha512_hex=sha512_hex,
        sha512_b64=sha512_b64,
        crc32c_b64=crc32c_b64,
        md5_b64=md5_b64,
        verified_size=verified_size,
        verified_crc32c=verified_crc32c,
        verified_sha256=verified_sha256,
        verified_sha512=verified_sha512,
        upstream_auth_level=auth_level,
        notes=notes,
    )
