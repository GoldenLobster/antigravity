# Installing on Arch Linux and EndeavourOS (Pacman)

**Supported architectures:** `x86_64`, `aarch64`  
*(Manjaro compatibility is expected when system libraries match Arch stable, subject to testing.)*

---

## Option A: Build Directly with the Maintained `PKGBUILD` (Recommended Public Flow)

The maintained `PKGBUILD` in [`packaging/arch/PKGBUILD`](../../packaging/arch/PKGBUILD) downloads the official tarball directly from Google Cloud Storage and installs a native Pacman package:

```bash
git clone https://github.com/linux-antigravity/linux-antigravity.git
cd linux-antigravity/packaging/arch
cp ../common/antigravity.desktop.in ../common/antigravity-launcher.sh .
makepkg -si
```

Or use the cross-distro local builder CLI:

```bash
python3 -m scripts.install_local --format arch --output-dir dist --install
```

---

## Option B: Installing from a Signed Pacman Repository (Authorized / Self-Hosted Mirror)

If you use a signed Linux Antigravity Pacman repository hosted at `REPO_URL`:

### 1. Import and sign the repository GPG key

```bash
curl -fsSL "${REPO_URL}/gpg-key.asc" -o /tmp/linux-antigravity.asc
sudo pacman-key --add /tmp/linux-antigravity.asc
# Replace <KEY_FINGERPRINT> with the published fingerprint:
sudo pacman-key --lsign-key <KEY_FINGERPRINT>
rm -f /tmp/linux-antigravity.asc
```

### 2. Add the repository to `/etc/pacman.conf`

```ini
[linux-antigravity]
SigLevel = Required DatabaseOptional
Server = https://<REPO_HOST>/repo/arch/$arch
```

### 3. Install Antigravity

```bash
sudo pacman -Sy antigravity
```

---

## Updating & Uninstalling

- **Update** (repository mode): `sudo pacman -Syu`
- **Uninstall**: `sudo pacman -Rns antigravity`

User data in `~/.config/Antigravity/` and `~/.gemini/` is never deleted on removal.
