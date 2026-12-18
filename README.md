# Linux Antigravity

> **Unofficial Community Project**: Linux Antigravity is a community-maintained Linux packaging and distribution infrastructure for the **Google Antigravity** desktop application. This project is **not** affiliated with, endorsed by, or maintained by Google LLC.

Google currently distributes the modern **Google Antigravity App (2.x)** for Linux as standalone `.tar.gz` archives (and AppImage binaries on Google Cloud Storage) rather than native DNF, APT, or Pacman repositories. Linux Antigravity provides native Linux packaging, desktop integration, release tracking, verification tooling, and GPG-signed repository infrastructure so Antigravity installs, upgrades, and uninstalls like any native Linux application.

---

## Licensing & Distribution Model

Google Antigravity is **proprietary software** governed by the [Google Terms of Service](https://policies.google.com/terms) and the [Google Antigravity Additional Terms of Service](https://antigravity.google/terms). Because Google does not grant a public third-party binary redistribution license:

1. **Public Mode (Default — Zero Binary Redistribution)**:
   - This public repository distributes **only MIT-licensed packaging recipes, verification tooling, release manifests, and CI/CD workflows**.
   - Users fetch official `.tar.gz` archives directly from Google's HTTPS release bucket (`https://storage.googleapis.com/antigravity-public/antigravity-hub/...`) via `antigravity-pkg` or the maintained Arch `PKGBUILD`, verify integrity, build a genuine native `.rpm`, `.deb`, `.pkg.tar.zst`, or `.AppImage` locally, and install it with their system package manager.
2. **Authorized / Private Native Repository Mode (`ALLOW_BINARY_REDISTRIBUTION=true`)**:
   - Organizations or maintainers holding redistribution authorization (or hosting an internal private mirror for their own machines/teams) can enable `ALLOW_BINARY_REDISTRIBUTION=true` to publish GPG-signed native RPM (`dnf`/`zypper`), APT (`apt`), and Pacman (`pacman`) repositories and sync with a private Open Build Service (OBS) instance.
   - Once a native repository is configured, installation and updates work directly via:
     - **Fedora / RHEL / Rocky / AlmaLinux**: `sudo dnf install antigravity`
     - **Debian / Ubuntu / Mint / Pop!_OS**: `sudo apt update && sudo apt install antigravity`
     - **Arch Linux / EndeavourOS**: `sudo pacman -S antigravity`

---

## Supported Distributions & Architectures

| Distribution Family | Package Format | Architectures | glibc Requirement | Test Evidence |
| :--- | :--- | :--- | :--- | :--- |
| Fedora, RHEL 8+, Rocky, AlmaLinux, openSUSE | RPM (`.rpm`) | `x86_64`, `aarch64` | `glibc >= 2.28` | Built & verified from official 2.42.0 archive; rootless RPM lifecycle & CI container tests |
| Debian 10+, Ubuntu 20.04+, Linux Mint, Pop!_OS | DEB (`.deb`) | `amd64`, `arm64` | `glibc >= 2.28` | Built & verified from official 2.42.0 archive; `dpkg-deb` metadata & CI container tests |
| Arch Linux, EndeavourOS (Manjaro compatible subject to testing) | Pacman (`.pkg.tar.zst` & `PKGBUILD`) | `x86_64`, `aarch64` | `glibc >= 2.28` | Built & verified from official 2.42.0 archive; `.PKGINFO`/`.MTREE`/`.INSTALL` & CI container tests |
| Other glibc Linux distributions | AppImage | `x86_64`, `aarch64` | `glibc >= 2.28` | Verified official GCS `Antigravity.AppImage` (SHA-512) + AppDir/SquashFS build pipeline |

> **Not currently supported**: **Alpine Linux (musl)** is not natively supported because Antigravity's Electron and `language_server` binaries are dynamically linked against `glibc` (`GLIBC_2.26`). **Flatpak** is not packaged because strict Flatpak sandboxing conflicts with Antigravity's local terminal, workspace, and developer toolchain workflows. See [docs/packaging/alpine-flatpak-analysis.md](docs/packaging/alpine-flatpak-analysis.md).

---

## Quick Installation

### Option 1: Direct-from-Google Local Native Package Builder (Recommended Public Flow)

Requires Python 3.10+ and your distribution's standard package-building utility (`rpm-build` on Fedora/RHEL/openSUSE, `dpkg-dev` on Debian/Ubuntu, or `tar` + `zstd` / `base-devel` on Arch).

```bash
git clone https://github.com/linux-antigravity/linux-antigravity.git
cd linux-antigravity

# Auto-detects your distro & architecture, downloads directly from Google over HTTPS,
# verifies integrity, builds a native package, and prints the install command:
python3 -m scripts.install_local --output-dir dist

# Or build and immediately install through your native package manager:
python3 -m scripts.install_local --output-dir dist --install
```

### Option 2: Distribution-Specific Guides (Local Build & Native Repository Setup)

- **Fedora / RHEL / Rocky / AlmaLinux / openSUSE**: [docs/installation/fedora-rhel-opensuse.md](docs/installation/fedora-rhel-opensuse.md) (and [GitHub Actions Native RPM Repo Setup](docs/installation/github-rpm-repo-setup.md))
- **Debian / Ubuntu / Linux Mint / Pop!_OS**: [docs/installation/debian-ubuntu.md](docs/installation/debian-ubuntu.md)
- **Arch Linux / EndeavourOS**: [docs/installation/arch.md](docs/installation/arch.md)
- **AppImage**: [docs/installation/appimage.md](docs/installation/appimage.md)

---

## What Gets Installed (Native Integration)

Every native package installs cleanly under standard FHS paths:

- `/opt/google-antigravity/` — Unmodified upstream Google Antigravity application files (including `antigravity-app`, `chrome-sandbox` with mode `4755`, `resources/app.asar`, and `resources/bin/language_server`).
- `/usr/bin/antigravity` — System-wide launcher wrapper (automatically unsets `APPIMAGE`, enables Ozone Wayland/X11 auto-detection, and honors `~/.config/antigravity-flags.conf`).
- `/usr/share/applications/antigravity.desktop` — Validated freedesktop launcher (`StartupWMClass=Antigravity`, `Categories=Development;IDE;`, `MimeType=x-scheme-handler/antigravity;` for browser OAuth sign-in return).
- `/usr/share/icons/hicolor/*/apps/antigravity.png` — Official 512×512 PNG application icon extracted directly from `resources/app.asar` (plus resized hicolor icons when Pillow is available).
- `/usr/share/licenses/antigravity/NOTICE.txt` — Proprietary terms and unofficial packaging notice.

### Upgrades & Uninstallation

- **Upgrades** replace package-owned files under `/opt/google-antigravity/` cleanly while preserving all user data (`~/.config/Antigravity/`, `~/.gemini/`, workspaces, extensions, and authentication credentials).
- **Self-updater compatibility**: Google Antigravity's built-in `electron-updater` explicitly disables self-updating on Linux whenever `APPIMAGE` is unset (`dist/updater.js`). Our `/usr/bin/antigravity` wrapper additionally executes `unset APPIMAGE`, so the system package manager remains authoritative without patching any proprietary Google binaries. See [docs/packaging/self-updater.md](docs/packaging/self-updater.md).
- **Uninstallation** (`sudo dnf remove antigravity`, `sudo apt remove antigravity`, `sudo pacman -Rns antigravity`) removes only package-owned system files and never deletes user configuration or credentials.

---

## Security & Trust Model

Linux Antigravity strictly separates three trust boundaries (full details in [SECURITY.md](SECURITY.md) and [docs/security/trust-model.md](docs/security/trust-model.md)):

1. **Google Upstream Authenticity**: All downloads use HTTPS-only allowlisted URLs under `https://storage.googleapis.com/antigravity-public/antigravity-hub/`. Google publishes an official SHA-512 digest for `linux-x64/Antigravity.AppImage` in `latest-x64-linux.yml`, while `.tar.gz` archives do not have detached `.sha256`/`.asc` signature files upstream and are verified using HTTPS transport + `Content-Length` + GCS `x-goog-hash` CRC32C. We explicitly label this verification level and never misrepresent unverified archives as cryptographically signed by Google.
2. **Project Package Integrity**: Safe tar extraction rejects path traversal, absolute paths, escaping symlinks, and special device files; upstream scripts are never executed during extraction.
3. **Repository & Package Signing**: Native RPM (`repomd.xml.asc`), APT (`InRelease` & `Release.gpg`), and Pacman (`.db.sig` & `.pkg.tar.zst.sig`) repositories are GPG-signed and atomically swapped only after verification passes.

---

## Known Limitations

- Google does not currently publish detached PGP signatures or `.sha256` files alongside Linux `.tar.gz` archives.
- Public mirroring of proprietary Google Antigravity binaries is disabled by default (`ALLOW_BINARY_REDISTRIBUTION=false`) to respect Google's Terms of Service.
- Ubuntu 24.04+ systems enforcing `kernel.apparmor_restrict_unprivileged_userns=1` may require either the packaged `4755` `chrome-sandbox` or installing the optional AppArmor profile in [`packaging/common/apparmor-antigravity`](packaging/common/apparmor-antigravity).
- Automated CI tests validate package metadata, repository signatures, and container install/upgrade/uninstall lifecycles; full interactive GUI rendering on KDE Plasma / GNOME requires manual verification on a desktop session.

---

## Documentation Index

- [Upstream Research Report](docs/research.md)
- [Architecture & Free Infrastructure Design](docs/packaging/architecture.md)
- [Open Build Service (OBS) Integration](docs/packaging/obs-integration.md)
- [Application Self-Updater Analysis](docs/packaging/self-updater.md)
- [Alpine & Flatpak Feasibility Analysis](docs/packaging/alpine-flatpak-analysis.md)
- [Security Trust Model](docs/security/trust-model.md)
- [Signing Key Lifecycle & Rotation](docs/security/signing-keys.md)
- [Testing & CI Verification](docs/development/testing-and-ci.md)
- [Contributing Guide](CONTRIBUTING.md)

---

## License

Original packaging scripts, metadata templates, workflows, tests, and documentation in this repository are licensed under the [MIT License](LICENSE). Google Antigravity itself is proprietary software owned by Google LLC.
