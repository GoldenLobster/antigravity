# Upstream Research: Google Antigravity Linux Distribution

This document records primary-source findings collected directly from Google's official Antigravity endpoints and the official `Antigravity.tar.gz` (`2.42.0-6194469217894400`, Electron `44.9.1`) Linux archive on 2026-12-18.

---

## 1. Distinct Google Antigravity Products (Do Not Confuse)

Google maintains multiple Antigravity surfaces on different release infrastructure:

| Product | Distribution Infrastructure | Target of This Project? |
| :--- | :--- | :--- |
| **Antigravity App (2.x)** | `storage.googleapis.com/antigravity-public/antigravity-hub/<ver>-<build>/linux-{x64,arm}/` | **Yes** |
| **Antigravity IDE** | `edgedl.me.gvt1.com/edgedl/release2/j0qc3/antigravity/stable/.../Antigravity%20IDE.tar.gz` | No (separate VS Code-based IDE) |
| **Legacy Antigravity 1.x** | `us-central1-apt.pkg.dev` / `us-central1-yum.pkg.dev` (deprecated for 2.x) | No |
| **Antigravity CLI (`agy`)** | `antigravity-cli-auto-updater-974169037036.us-central1.run.app/manifests/linux_amd64.json` | No (separate CLI binary) |

---

## 2. Official Release Detection Sources

1. **Primary Structured API (Electron Updater Manifest)**:
   - Embedded inside the official archive at `resources/app-update.yml`:
     ```yaml
     provider: generic
     url: https://antigravity-hub-auto-updater-974169037036.us-central1.run.app/manifest/
     updaterCacheDirName: antigravity-updater
     ```
   - `GET https://antigravity-hub-auto-updater-974169037036.us-central1.run.app/manifest/latest-x64-linux.yml` returns HTTP 200 YAML containing:
     - `version`: e.g., `2.42.0`
     - `files[0].url`: exact GCS path containing `<version>-<build_id>` (`2.42.0-6194469217894400/linux-x64/Antigravity.AppImage`)
     - `files[0].sha512`: Base64-encoded SHA-512 for `linux-x64/Antigravity.AppImage`
     - `files[0].size`: exact byte length (`244057424`)
   - Note: `latest-arm64-linux.yml`, `latest-arm-linux.yml`, and `latest-aarch64-linux.yml` currently return HTTP 404.

2. **Secondary Structured Source (Official Markdown Docs)**:
   - `GET https://antigravity.google/docs/getting-started.md` returns clean Markdown containing direct HTTPS links for both architectures under `### Antigravity App`:
     - `https://storage.googleapis.com/antigravity-public/antigravity-hub/<ver>-<build>/linux-x64/Antigravity.tar.gz`
     - `https://storage.googleapis.com/antigravity-public/antigravity-hub/<ver>-<build>/linux-arm/Antigravity.tar.gz`

3. **Isolated Fallback HTML Scraper**:
   - `GET https://antigravity.google/download` embeds the same `antigravity-public/antigravity-hub` URLs alongside Antigravity IDE URLs; `scripts/upstream/html_scraper.py` strictly filters for `antigravity-public/antigravity-hub` only.

4. **GCS Availability & Checksums**:
   - Direct GCS bucket listing (`GET /antigravity-public?prefix=...`) returns HTTP 403/401 (listing disabled).
   - Direct `HEAD` on all four artifacts (`linux-x64/Antigravity.tar.gz`, `linux-arm/Antigravity.tar.gz`, `linux-x64/Antigravity.AppImage`, `linux-arm/Antigravity.AppImage`) returns HTTP 200 with `Content-Length`, `ETag`, `Last-Modified`, and `x-goog-hash: crc32c=<base64>`.
   - Detached checksum/signature files (`.sha256`, `.sha512`, `.asc`, `SHA256SUMS`) return HTTP 404.

---

## 3. Inspected Archive Layout (`Antigravity-2.42.0-x64.tar.gz`)

- **Archive size**: 234,426,772 bytes (uncompressed ~600 MB, 488 entries).
- **Top-level directory**: `Antigravity-x64/` (dynamically discovered during packaging to handle `Antigravity-arm64/` or future naming changes).
- **Main executable**: `antigravity-app` (228.8 MB ELF binary, Electron `44.9.1`). Note that Google's getting-started doc generically mentions `./Antigravity`, whereas the actual executable inside the tarball is `antigravity-app`.
- **Helper binaries**:
  - `chrome-sandbox` (15,232 bytes, shipped mode `0755` in tarball; requires `4755 root:root` when unprivileged user namespaces are unavailable).
  - `chrome_crashpad_handler` (1.9 MB).
  - `resources/bin/language_server` (280.5 MB ELF binary).
- **Bundled shared libraries**: `libffmpeg.so`, `libvulkan.so.1`, `libvk_swiftshader.so`.
- **Desktop integration**:
  - No `.desktop` file is shipped in the `.tar.gz`.
  - `resources/app.asar` contains `package.json` (`name: "antigravity"`, `productName: "Antigravity"`, `desktopName: "antigravity-app.desktop"`, `version: "2.42.0"`, `description: "Antigravity - Agentic Desktop Application"`) and the official **512×512 PNG icon** at `icon.png` (48,633 bytes).
  - `dist/remote/signInReturn.js` & `dist/main.js` register `x-scheme-handler/antigravity` (`antigravity://oauth-success`) for browser OAuth sign-in return.

---

## 4. ELF Dependencies & glibc Compatibility

Inspected via `readelf -d` and `readelf -V`:

- **Dynamic linker**: `ld-linux-x86-64.so.2` (strictly glibc-linked).
- **Maximum glibc symbol versions**:
  - `antigravity-app`: `GLIBC_2.25`
  - `resources/bin/language_server`: `GLIBC_2.26`
  - Official documented floor: `glibc >= 2.28`, `glibcxx >= 3.4.25` (Ubuntu 20.04+, Debian 10+, Fedora 36+, RHEL 8+).
- **Required system shared libraries**: `libglib-2.0`, `libgobject-2.0`, `libgio-2.0`, `libnspr4`, `libnss3`, `libnssutil3`, `libsmime3`, `libatk-1.0`, `libatk-bridge-2.0`, `libcups`, `libdbus-1`, `libcairo`, `libgtk-3`, `libpango-1.0`, `libX11`, `libXcomposite`, `libXdamage`, `libXext`, `libXfixes`, `libXrandr`, `libgbm`, `libexpat`, `libxcb`, `libxkbcommon`, `libudev`, `libasound`, `libatspi`, `libgcc_s`, `libc`.

---

## 5. Internal Self-Updater Behavior

Inspected directly in `resources/app.asar` -> `dist/updater.js`:

```js
// On Linux only AppImages update themselves (.debs use apt).
if (process.platform === 'linux' && electron_1.app.isPackaged && !process.env.APPIMAGE) {
    console.log('[AutoUpdater] Disabled: this install does not update itself.');
    broadcastState({ type: types_1.UpdateState.Disabled });
    return;
}
```

Native RPM, DEB, and Pacman installs therefore disable self-updating automatically without modifying any Google binaries.

---

## 6. Licensing & Redistribution Findings

- `https://antigravity.google/terms` establishes that Google Antigravity is proprietary software governed by the Google Universal Terms of Service and Google Antigravity Additional Terms of Service.
- Neither document grants public third-party binary redistribution rights.
- Public `build.opensuse.org` (OBS) policy likewise restricts hosting proprietary binaries without redistribution authorization.
- Accordingly, Linux Antigravity defaults to **recipe-only public distribution + direct-from-Google local native building**, while providing a complete, tested, GPG-signed repository and OBS publishing pipeline gated behind `ALLOW_BINARY_REDISTRIBUTION=true` for authorized or private deployments.
