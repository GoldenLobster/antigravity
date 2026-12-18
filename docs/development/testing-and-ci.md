# Testing & Quality Assurance

Linux Antigravity separates **automated packaging/repository verification** from **manual desktop GUI verification** so claims of support always match real test evidence.

---

## 1. Automated Unit, Packaging, and Repository Tests

Run locally with:

```bash
make test
# or:
python3 tests/run_tests.py
# or:
pytest -v
```

Automated tests cover:
- Upstream release detection across official YAML manifest, Getting Started Markdown, and isolated HTML fallback (`tests/test_release_detection.py`)
- Non-strict SemVer + build-ID comparison and RPM/DEB/Arch version formatting (`tests/test_version_comparison.py`)
- Archive security: path traversal, absolute paths, symlink escapes, FIFOs/devices, setuid stripping, ASAR icon & executable discovery (`tests/test_archive_validation.py`)
- Integrity verification: RFC 3720 CRC32C vectors, GCS `x-goog-hash` parsing, HTTPS host allowlisting, auth-level classification (`tests/test_verifier.py`)
- Staging & state safety: FHS layout, `desktop-file-validate`, `/usr/bin/antigravity` `unset APPIMAGE`, atomic `releases.json` failure preservation (`tests/test_package_metadata.py`)
- Native package creation & inspection: RPM (`rpmbuild` + `rpm -qp` + rootless install/upgrade/remove lifecycle), DEB (`dpkg-deb`), Pacman (`.pkg.tar.zst` + `PKGBUILD`/`.SRCINFO`), AppDir/AppImage (`tests/test_package_builders.py`)
- Repository publishing & GPG signing: `ALLOW_BINARY_REDISTRIBUTION` guard, signed RPM `repomd.xml.asc`, APT `InRelease`/`Release.gpg`, Pacman `.db.sig`/`.pkg.sig`, atomic swap failure protection (`tests/test_repository_publishing.py`)

---

## 2. Automated Distribution Container Lifecycle Tests (CI)

`.github/workflows/test-packages.yml` runs real distribution containers (`fedora:41`, `ubuntu:24.04`, `debian:12`, `archlinux:latest`) to verify:

1. Fresh installation succeeds via `dnf`, `apt-get`, or `pacman`.
2. `/usr/bin/antigravity` and `/opt/google-antigravity/antigravity-app` exist and are executable.
3. `/usr/share/applications/antigravity.desktop` passes `desktop-file-validate`.
4. `/usr/share/icons/hicolor/512x512/apps/antigravity.png` is installed.
5. Uninstallation removes `/opt/google-antigravity`, `/usr/bin/antigravity`, and `.desktop` cleanly.
6. Simulated user data (`/root/.config/Antigravity/settings.json` and `/root/.gemini/auth.json`) survives uninstallation untouched.

---

## 3. Manual Desktop GUI Verification Checklist

Container CI cannot verify live compositor rendering or interactive OAuth sign-in. Before tagging a major packaging change, verify manually on a desktop session (KDE Plasma / GNOME, Wayland & X11):

- [ ] Antigravity appears in the application launcher with the official icon.
- [ ] Launching from the menu opens the desktop window without an extra terminal window.
- [ ] Running `antigravity` from a terminal opens the application cleanly.
- [ ] Browser OAuth sign-in returns to the app via `antigravity://` (`x-scheme-handler/antigravity`).
- [ ] Upgrading from a previous package version preserves sign-in state, settings, extensions, and workspaces.
- [ ] Removing the package removes menu entries and `/opt/google-antigravity` while preserving `~/.config/Antigravity` and `~/.gemini`.
