# Application Self-Updater Compatibility

## Verified Upstream Behavior

We inspected Google Antigravity `2.42.0` (`resources/app.asar` -> `dist/updater.js` and `resources/app-update.yml`) directly without modifying any binaries.

1. `resources/app-update.yml` configures `electron-updater` to poll:
   ```yaml
   provider: generic
   url: https://antigravity-hub-auto-updater-974169037036.us-central1.run.app/manifest/
   updaterCacheDirName: antigravity-updater
   ```
2. On Linux, `dist/updater.js` explicitly checks for `process.env.APPIMAGE` before initializing `electron-updater`:
   ```js
   // On Linux only AppImages update themselves (.debs use apt).
   if (process.platform === 'linux' && electron_1.app.isPackaged && !process.env.APPIMAGE) {
       console.log('[AutoUpdater] Disabled: this install does not update itself.');
       broadcastState({ type: types_1.UpdateState.Disabled });
       return;
   }
   ```

## How Linux Antigravity Guarantees System Package Manager Authority

- **Native RPM, DEB, and Pacman installs** live under root-owned `/opt/google-antigravity/` and are launched through `/usr/bin/antigravity`.
- `/usr/bin/antigravity` explicitly executes `unset APPIMAGE` before `exec /opt/google-antigravity/antigravity-app "$@"`.
- Consequently:
  - No proprietary Google binaries or `app.asar` files are ever patched or modified.
  - Antigravity detects `!process.env.APPIMAGE`, disables its internal self-updater cleanly, and never attempts to overwrite root-owned package files in `/opt/google-antigravity/`.
  - `dnf`, `zypper`, `apt`, and `pacman` remain the sole authoritative update mechanisms.
- **AppImage runs** intentionally preserve `APPIMAGE` by default (unless `LINUX_ANTIGRAVITY_DISABLE_SELF_UPDATE=1` is set in our `packaging/appimage/AppRun`), matching upstream AppImage self-update behavior.

## Caveat for Future Releases

Because this behavior relies on upstream's `dist/updater.js` guard, our release pipeline inspects `resources/app-update.yml` during staging and maintainers should re-verify `dist/updater.js` whenever major Electron/updater changes occur upstream.
