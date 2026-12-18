# Architecture & Free Infrastructure Design

## End-to-End Pipeline

```text
Google Official Endpoints
  1. Official updater YAML manifest (Cloud Run)
  2. Official getting-started.md (antigravity.google)
  3. Isolated HTML fallback (antigravity.google/download)
             |
             v
GitHub Actions: check-upstream.yml (every 6h + workflow_dispatch)
  - Cross-check sources & probe HTTPS HEAD on x86_64 + aarch64
  - Compare against data/releases.json via scripts/common/version.py
             | (only if newer release detected)
             v
GitHub Actions: build-packages.yml (matrix: x86_64, aarch64)
  - HTTPS-only allowlisted download from storage.googleapis.com
  - Verify Content-Length, GCS CRC32C (and SHA-512 when available)
  - Safe extraction (path traversal, symlink, device, SUID protection)
  - Dynamic executable & official icon discovery from resources/app.asar
  - Build RPM, DEB, Pacman (.pkg.tar.zst), AppDir/AppImage
             |
             v
GitHub Actions: test-packages.yml
  - 30+ automated unit/packaging/signing tests
  - Container install -> upgrade -> uninstall -> user-data preservation tests
    (Fedora, Ubuntu, Debian, Arch Linux)
             | (only if ALL validations pass)
             v
GitHub Actions: publish-packages.yml
  - Atomically update data/releases.json, PKGBUILD, .SRCINFO
  - Public default: publish recipe/manifest GitHub Release + Pages status site
  - Authorized/private mode (ALLOW_BINARY_REDISTRIBUTION=true):
      * GPG-sign RPM repodata, APT InRelease/Release.gpg, Pacman .db.sig/.pkg.sig
      * Atomic directory swap into published repository
      * Optional sync to private Open Build Service (OBS) instance
```

## Free-Tier Infrastructure Budget & Limits

Designed to operate at **\$0/month** on public GitHub infrastructure:

| Component | Free-Tier Policy & Design Mitigation |
| :--- | :--- |
| **GitHub Actions (public repo)** | Unlimited standard Linux runner minutes; workflows are modularized and gated so builds only run when a genuinely newer upstream release is detected. |
| **GitHub Actions Artifacts** | 500 MB free storage cap on Free plan; `build-packages.yml` sets `retention-days: 1` so transient ~900 MB build artifacts never accumulate across releases. |
| **GitHub Pages** | 1 GB published site soft limit, 100 GB/month soft bandwidth limit. Ideal for the documentation site, live `data/releases.json` status, and recipe metadata. Because each Antigravity binary package is ~210–240 MB, hosting multi-arch RPM+DEB+Pacman binaries directly on GitHub Pages would exceed 1 GB — authorized binary mirrors should use GitHub Releases assets (2 GB per file limit), a private OBS instance, or Cloudflare R2 free tier. |
| **GitHub Releases** | Supports up to 2 GB per individual release asset with no strict total release count cap for public repositories. |
| **Open Build Service** | Free public `build.opensuse.org` is reserved for redistributable open-source software; see [obs-integration.md](obs-integration.md). |

## Failure Isolation

- `publish-packages.yml` depends strictly on `needs: [check, build, test]`.
- `scripts/common/state.py` writes `data/releases.json` via temporary file + `fsync` + `os.replace` and never overwrites `current_release` on failure.
- `scripts/publishing/publish_repositories.py` builds, signs, and GPG-verifies the entire repository in a sibling temporary directory before performing an atomic `os.replace` swap.
