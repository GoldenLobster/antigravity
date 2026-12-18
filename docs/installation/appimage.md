# Running Google Antigravity as an AppImage

For glibc-based Linux distributions without a dedicated RPM, DEB, or Pacman repository (such as Solus, NixOS with `appimage-run`, Void glibc, or Gentoo), AppImage provides a portable option.

---

## Upstream Official AppImage (Verified with Google's Official SHA-512)

During upstream research we verified that Google already publishes official `Antigravity.AppImage` binaries on Google Cloud Storage alongside `.tar.gz` archives:

- `x86_64`: `https://storage.googleapis.com/antigravity-public/antigravity-hub/<version>-<build>/linux-x64/Antigravity.AppImage`
- `aarch64`: `https://storage.googleapis.com/antigravity-public/antigravity-hub/<version>-<build>/linux-arm/Antigravity.AppImage`

Moreover, Google's official updater manifest (`https://antigravity-hub-auto-updater-974169037036.us-central1.run.app/manifest/latest-x64-linux.yml`) publishes an authoritative **SHA-512** checksum for `linux-x64/Antigravity.AppImage`.

### Download & Verify Official AppImage

```bash
python3 -m scripts.upstream.release_checker --output-json /tmp/ag.json
# Inspect the official AppImage URL and manifest_sha512_b64 in /tmp/ag.json, then download & verify:
python3 -m scripts.upstream.downloader \
  --url "$(python3 -c 'import json; print(json.load(open("/tmp/ag.json"))["artifacts"]["x86_64"]["appimage"]["url"])')" \
  --expected-sha512-b64 "$(python3 -c 'import json; print(json.load(open("/tmp/ag.json"))["artifacts"]["x86_64"]["appimage"]["manifest_sha512_b64"])')" \
  --output ~/Applications/Antigravity.AppImage
chmod +x ~/Applications/Antigravity.AppImage
```

---

## Building a Reproducible AppImage from the Official `.tar.gz`

You can also convert the official `.tar.gz` into an AppDir/AppImage locally:

```bash
python3 -m scripts.install_local --format appimage --output-dir dist
```

- When `appimagetool` is installed in `PATH`, this produces a runnable `Antigravity-<version>-<arch>.AppImage`.
- When `appimagetool` is not installed, `build_appimage.py` produces a verified `Antigravity-<version>-<arch>.AppDir.squashfs` payload and clearly documents that `appimagetool` is needed to prepend the AppImage Type-2 ELF runtime.

---

## Runtime & Desktop Integration Notes

- **FUSE requirement**: Type-2 AppImages require `libfuse2` (`fuse` / `libfuse2t64`). On systems without FUSE2, launch with:
  ```bash
  ./Antigravity.AppImage --appimage-extract-and-run
  ```
- **Desktop integration**: Use [AppImageLauncher](https://github.com/TheAssassin/AppImageLauncher) or Gear Lever, or extract the `.desktop` and icon files from the AppImage.
- **Self-updater behavior**: Unlike native RPM/DEB/Pacman packages, an AppImage exports `APPIMAGE`, so Google's built-in `electron-updater` remains active unless you export `LINUX_ANTIGRAVITY_DISABLE_SELF_UPDATE=1` (supported by our `packaging/appimage/AppRun`).
