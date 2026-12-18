"""HTTPS-only streaming downloader for official Google Antigravity archives."""

from __future__ import annotations

import argparse
import json
import os
from pathlib import Path
import sys
import time
from typing import Optional
import urllib.error
import urllib.request

from scripts.upstream.verifier import (
    VerificationResult,
    parse_x_goog_hash,
    validate_official_archive_url,
    verify_archive,
)

DEFAULT_USER_AGENT = "linux-antigravity-downloader/1.0"


def download_and_verify(
    url: str,
    dest_path: Path,
    *,
    expected_size: Optional[int] = None,
    expected_crc32c_b64: Optional[str] = None,
    expected_sha256: Optional[str] = None,
    expected_sha512_b64: Optional[str] = None,
    max_retries: int = 3,
    timeout: int = 180,
    verify_crc32c: bool = True,
) -> VerificationResult:
    """Download an official Antigravity archive over HTTPS with retries and verify it."""
    validate_official_archive_url(url)
    dest_path.parent.mkdir(parents=True, exist_ok=True)
    part_path = dest_path.with_suffix(dest_path.suffix + ".part")

    last_error: Optional[Exception] = None
    header_size: Optional[int] = expected_size
    header_crc32c: Optional[str] = expected_crc32c_b64

    for attempt in range(1, max_retries + 1):
        try:
            req = urllib.request.Request(url, headers={"User-Agent": DEFAULT_USER_AGENT})
            with urllib.request.urlopen(req, timeout=timeout) as resp:
                # Re-validate final URL after any HTTP redirects
                validate_official_archive_url(resp.geturl())

                cl = resp.headers.get("Content-Length")
                if cl and cl.isdigit():
                    resp_len = int(cl)
                    if expected_size is not None and resp_len != expected_size:
                        raise ValueError(
                            f"HTTP Content-Length {resp_len} disagrees with expected {expected_size}"
                        )
                    header_size = resp_len

                goog_hashes = parse_x_goog_hash(resp.headers.get_all("x-goog-hash"))
                if "crc32c" in goog_hashes:
                    if expected_crc32c_b64 and goog_hashes["crc32c"] != expected_crc32c_b64:
                        raise ValueError(
                            f"HTTP x-goog-hash crc32c {goog_hashes['crc32c']} "
                            f"disagrees with expected {expected_crc32c_b64}"
                        )
                    header_crc32c = goog_hashes["crc32c"]

                with open(part_path, "wb") as out_fp:
                    while True:
                        chunk = resp.read(1024 * 1024)
                        if not chunk:
                            break
                        out_fp.write(chunk)
                    out_fp.flush()
                    os.fsync(out_fp.fileno())
            break
        except (urllib.error.URLError, TimeoutError, OSError) as exc:
            last_error = exc
            if part_path.exists():
                part_path.unlink(missing_ok=True)
            if attempt < max_retries:
                time.sleep(2**attempt)
            else:
                raise RuntimeError(
                    f"Failed to download {url} after {max_retries} attempts: {last_error}"
                ) from exc

    try:
        result = verify_archive(
            part_path,
            expected_size=header_size,
            expected_crc32c_b64=header_crc32c if verify_crc32c else None,
            expected_sha256=expected_sha256,
            expected_sha512_b64=expected_sha512_b64,
            compute_crc32c=verify_crc32c and bool(header_crc32c),
        )
    except Exception:
        part_path.unlink(missing_ok=True)
        raise

    os.replace(part_path, dest_path)
    return VerificationResult(
        **{**result.to_dict(), "path": str(dest_path)}
    )


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Download and verify an official Google Antigravity Linux archive."
    )
    parser.add_argument("--url", required=True, help="Official HTTPS GCS archive URL")
    parser.add_argument("--output", required=True, type=Path, help="Destination file path")
    parser.add_argument("--expected-size", type=int, default=None)
    parser.add_argument("--expected-crc32c", default=None)
    parser.add_argument("--expected-sha256", default=None)
    parser.add_argument("--expected-sha512-b64", default=None)
    parser.add_argument(
        "--skip-crc32c",
        action="store_true",
        help="Skip CRC32C check when SHA-256 or SHA-512 is already enforced",
    )
    args = parser.parse_args(argv)

    result = download_and_verify(
        args.url,
        args.output,
        expected_size=args.expected_size,
        expected_crc32c_b64=args.expected_crc32c,
        expected_sha256=args.expected_sha256,
        expected_sha512_b64=args.expected_sha512_b64,
        verify_crc32c=not args.skip_crc32c,
    )
    print(json.dumps(result.to_dict(), indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
