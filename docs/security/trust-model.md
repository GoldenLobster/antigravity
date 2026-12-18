# Security Trust Model

Linux Antigravity explicitly separates three distinct trust mechanisms so users always understand exactly what is verified and by whom.

## 1. Google Upstream Authenticity

- **What Google provides today (verified 2026-12-18):**
  - HTTPS downloads from `storage.googleapis.com/antigravity-public/antigravity-hub/<version>-<build>/...`.
  - Exact `Content-Length`, `ETag`, `Last-Modified`, and `x-goog-hash: crc32c=<base64>` HTTP headers on every GCS object.
  - Official `latest-x64-linux.yml` YAML manifest on `antigravity-hub-auto-updater-974169037036.us-central1.run.app` containing an authoritative SHA-512 checksum for `linux-x64/Antigravity.AppImage`.
- **What Google does NOT provide today:**
  - No detached PGP (`.asc`), Sigstore/Cosign, or `.sha256`/`.sha512` checksum files for `linux-x64/Antigravity.tar.gz` or `linux-arm/Antigravity.tar.gz`.
- **How `scripts/upstream/verifier.py` handles this honestly:**
  - Enforces HTTPS-only and strict host/path allowlisting (including after redirects).
  - Verifies `Content-Length` and Castagnoli `CRC32C` against GCS `x-goog-hash` on every download.
  - Verifies official `SHA-512` whenever present in the manifest.
  - Records `upstream_auth_level` explicitly (`manifest_sha512`, `transport_and_gcs_crc32c`, or `unverified`) — never claiming cryptographic upstream signature verification where Google does not provide one.

## 2. Project Packaging Integrity

- Safe archive extraction (`scripts/common/archive.py`) blocks path traversal (`..`), absolute paths, escaping symlinks/hardlinks, device files, FIFOs, and unexpected setuid/setgid bits.
- No upstream code or script is ever executed during package building.
- Unmodified Google binaries are placed under root-owned `/opt/google-antigravity/`; only external FHS metadata (`/usr/bin/antigravity`, `.desktop`, extracted official icon, license notice) is added.

## 3. Repository & Package Signing

- Native repositories built by `scripts/publishing/publish_repositories.py` sign:
  - **RPM**: `repodata/repomd.xml.asc` (enabling `repo_gpgcheck=1` alongside `gpgcheck=1`).
  - **APT**: `dists/stable/InRelease` (clearsigned) and `dists/stable/Release.gpg` (detached) consumed via DEB822 `Signed-By: /usr/share/keyrings/linux-antigravity.gpg`.
  - **Pacman**: Per-package `*.pkg.tar.zst.sig` (embedded as `%PGPSIG%` in `desc`) plus `linux-antigravity.db.sig`.
- Users are **never** instructed to disable GPG signature verification (`--nogpgcheck`, `[trusted=yes]`, `SigLevel = Never`).
