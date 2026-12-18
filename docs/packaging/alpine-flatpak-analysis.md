# Alpine Linux (APK) and Flatpak Feasibility Analysis

Linux Antigravity prioritizes genuinely working, well-integrated packages over advertising unsupported formats. Below is our technical assessment of Alpine Linux and Flatpak.

---

## Alpine Linux (APK) — Not Natively Supported

ELF dynamic inspection (`readelf -d` / `readelf -V`) of Google Antigravity `2.42.0` confirms:

- Both `antigravity-app` (Electron `44.9.1`) and `resources/bin/language_server` require the GNU dynamic linker (`/lib64/ld-linux-x86-64.so.2`) and `glibc` symbols up to `GLIBC_2.26` (plus GTK3, NSS, NSPR, libcups, libgbm, and systemd/udev shared libraries).
- Alpine Linux uses **musl libc**, which is ABI-incompatible with glibc-linked Electron/Chromium and Go/C++ language server binaries.
- Compatibility shims such as `gcompat` are insufficient for full Chromium/Electron GPU/sandbox/NSS runtime requirements and produce fragile crashes.

**Recommended workaround for Alpine users:** Run Antigravity inside a glibc container via [Distrobox](https://distrobox.it/) (e.g., Fedora or Debian container with `distrobox-export --app antigravity`).

---

## Flatpak — Not Packaged

Wrapping a proprietary AI agentic development environment inside a Flatpak sandbox creates a fundamental architectural conflict:

1. Antigravity's core workflow launches local terminals, accesses user git repositories, invokes host compilers/runtimes/Docker/Podman/Android SDK/SSH agents, and runs its own Chromium sandbox + terminal sandbox.
2. Achieving functional parity inside Flatpak would require granting `--filesystem=host`, `--talk-name=org.freedesktop.Flatpak` (host spawn escape), and disabling nested Chromium sandboxing — which nullifies Flatpak's security model while introducing subtle path-mapping and portal bugs.
3. Furthermore, Flathub requires either redistribution permission or an `extra-data` fetcher; without stable version-pinned official upstream checksums for `.tar.gz` archives, an `extra-data` Flatpak would break whenever Google rotates releases or lacks upstream SHA-256 verification.

For these reasons, native RPM, DEB, Pacman packages and AppImage are the supported, honest distribution targets.
