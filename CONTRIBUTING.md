# Contributing to Linux Antigravity

Thank you for helping improve Linux packaging for Google Antigravity!

## Development Setup

Linux Antigravity's core scripts use **Python 3.10+ standard library only** (no third-party Python dependencies required for runtime). Optional speedups and test tools:

- `pytest` (optional; `python3 tests/run_tests.py` runs the entire test suite even without `pytest`)
- `google-crc32c` (optional C-accelerated CRC32C for fast verification of 230+ MB archives)
- Native packaging tools for local testing:
  - **Fedora / RHEL / openSUSE**: `rpm-build`, `dpkg`, `zstd`, `desktop-file-utils`, `squashfs-tools`, `gnupg2`
  - **Debian / Ubuntu**: `rpm`, `dpkg-dev`, `zstd`, `desktop-file-utils`, `squashfs-tools`, `gnupg`
  - **Arch Linux**: `base-devel`, `rpm-tools`, `dpkg`, `zstd`, `desktop-file-utils`, `squashfs-tools`, `gnupg`

## Running Tests

```bash
make test
# or:
python3 tests/run_tests.py
# or with pytest:
pytest -v
```

## Guidelines

1. **Never fabricate upstream metadata**: Do not hardcode invented versions, checksums, URLs, or internal binary paths. Always validate against real upstream archives or deterministic test fixtures.
2. **Never commit proprietary binaries or private keys**: Keep this repository strictly MIT-licensed code, recipes, and metadata.
3. **Never modify proprietary Google binaries**: Desktop integration and self-updater handling must use documented runtime behavior or external wrappers.
4. **Preserve user data**: Package scripts must never touch `$HOME`, `~/.config/Antigravity`, `~/.gemini`, or user workspaces.
5. **Run all tests before opening a PR**: Ensure `make test` passes cleanly and update documentation whenever packaging behavior changes.
