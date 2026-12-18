# Security Policy

## Trust Boundaries

Linux Antigravity maintains a strict separation between three independent trust layers:

1. **Google Upstream Authenticity**:
   - All upstream requests are restricted to HTTPS on allowlisted Google hosts:
     - `antigravity-hub-auto-updater-974169037036.us-central1.run.app` (official updater YAML manifest)
     - `antigravity.google` (official documentation & download page)
     - `storage.googleapis.com/antigravity-public/antigravity-hub/` (official GCS release bucket)
   - For `linux-x64/Antigravity.AppImage`, Google's official `latest-x64-linux.yml` manifest provides an authoritative SHA-512 checksum (`upstream_auth_level = "manifest_sha512"`).
   - For `.tar.gz` archives, Google currently does **not** publish detached `.sha256`, `.sha512`, or PGP `.asc` files. Downloads are verified via HTTPS TLS transport, exact `Content-Length`, and GCS `x-goog-hash` CRC32C (`upstream_auth_level = "transport_and_gcs_crc32c"`). This project never claims cryptographic upstream signatures where Google does not provide them.

2. **Packaging & Build Pipeline Integrity**:
   - Archive extraction (`scripts/common/archive.py`) rejects absolute paths, `..` path traversal, escaping symlinks/hardlinks, character/block devices, and FIFOs, and strips setuid/setgid bits during extraction.
   - No scripts from downloaded upstream archives are ever executed at build time.
   - GitHub Actions workflows enforce top-level `permissions: {}` with minimal per-job permissions and pass upstream metadata strictly through `env:` bindings rather than shell string interpolation.

3. **Repository & Package Signing**:
   - When deploying native repositories (`ALLOW_BINARY_REDISTRIBUTION=true`), RPM (`repomd.xml.asc`), APT (`InRelease`, `Release.gpg`), and Pacman (`*.pkg.tar.zst.sig`, `*.db.sig`) metadata are GPG-signed and verified prior to atomic publication.
   - Private signing keys are **never** committed to the repository. See [docs/security/signing-keys.md](docs/security/signing-keys.md) for generation, secret storage, and rotation procedures.

## Reporting a Vulnerability

If you discover a security vulnerability in the Linux Antigravity packaging scripts, archive handling, repository publishing, or GitHub Actions workflows:

- **Do not** open a public issue with exploit details.
- Report it privately via GitHub Security Advisories for this repository, or email `security@linux-antigravity.org`.
- For vulnerabilities in the **Google Antigravity application itself**, report them directly to Google via the [Google Vulnerability Reward Program](https://bughunters.google.com/).
