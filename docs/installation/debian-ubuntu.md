# Installing on Debian, Ubuntu, Linux Mint, and Pop!_OS (DEB)

**Supported architectures:** `amd64` (`x86_64`), `arm64` (`aarch64`)  
**Minimum runtime:** `glibc >= 2.28` (Debian 10+, Ubuntu 20.04+, Linux Mint 20+, Pop!_OS 20.04+)

---

## Option A: Direct-from-Google Local DEB Build (Default Public Flow)

### 1. Install build prerequisites

```bash
sudo apt update
sudo apt install -y python3 dpkg-dev desktop-file-utils
```

### 2. Build and install Antigravity

```bash
git clone https://github.com/linux-antigravity/linux-antigravity.git
cd linux-antigravity
python3 -m scripts.install_local --format deb --output-dir dist --install
```

---

## Option B: Installing from a Native APT Repository (Authorized / Self-Hosted Mirror)

If you use a signed Linux Antigravity APT repository hosted at `REPO_URL`:

```bash
sudo install -d -m 0755 /usr/share/keyrings
curl -fsSL "${REPO_URL}/gpg-key.gpg" | sudo tee /usr/share/keyrings/linux-antigravity.gpg >/dev/null
sudo curl -fsSL "${REPO_URL}/antigravity.sources" -o /etc/apt/sources.list.d/antigravity.sources
sudo apt update
sudo apt install -y antigravity
```

---

## Ubuntu 24.04+ AppArmor & Sandbox Note

Ubuntu 24.04+ enables `kernel.apparmor_restrict_unprivileged_userns=1` by default. Our package automatically sets `4755 root:root` on `/opt/google-antigravity/chrome-sandbox` during `postinst`. If you prefer using unprivileged user namespaces without SUID, install the optional AppArmor profile included in this repository:

```bash
sudo install -m 0644 packaging/common/apparmor-antigravity /etc/apparmor.d/antigravity
sudo apparmor_parser -r /etc/apparmor.d/antigravity
```

---

## Updating & Uninstalling

- **Update** (repository mode): `sudo apt update && sudo apt upgrade antigravity`
- **Uninstall**: `sudo apt remove antigravity`

Neither `apt remove` nor `apt purge` touches user settings, OAuth credentials, extensions, or workspaces under `$HOME`.
