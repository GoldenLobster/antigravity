# Installing on Fedora, RHEL, Rocky Linux, AlmaLinux, and openSUSE (RPM)

**Supported architectures:** `x86_64`, `aarch64`  
**Minimum runtime:** `glibc >= 2.28` (Fedora 36+, RHEL 8+, Rocky 8+, AlmaLinux 8+, openSUSE Leap 15.6 / Tumbleweed)

---

## Option A: Direct-from-Google Local RPM Build (Default Public Flow)

This flow downloads the official `.tar.gz` directly from Google over HTTPS, verifies it, builds a native `.rpm` locally, and installs it through `dnf` or `zypper` without relying on third-party binary mirrors.

### 1. Install build prerequisites

**Fedora / RHEL / Rocky / AlmaLinux:**
```bash
sudo dnf install -y python3 rpm-build desktop-file-utils
```

**openSUSE:**
```bash
sudo zypper install -y python3 rpm-build desktop-file-utils
```

### 2. Build and install Antigravity

```bash
git clone https://github.com/linux-antigravity/linux-antigravity.git
cd linux-antigravity
python3 -m scripts.install_local --format rpm --output-dir dist --install
```

---

## Option B: Installing from a Native RPM Repository (GitHub Actions + Pages / Self-Hosted Mirror)

See [github-rpm-repo-setup.md](github-rpm-repo-setup.md) to enable automatic 6-hour GPG-signed RPM repository publishing directly from this GitHub repository (`.rpm` binaries on GitHub Releases, `repodata/` on GitHub Pages).

If your repository is published at `REPO_URL` (for example `https://<your-username>.github.io/<your-repo>/repo`):

### Fedora / RHEL / Rocky / AlmaLinux

```bash
sudo curl -fsSL "${REPO_URL}/antigravity.repo" -o /etc/yum.repos.d/antigravity.repo
sudo dnf install -y antigravity
```

### openSUSE

```bash
sudo zypper addrepo --refresh "${REPO_URL}/antigravity.repo"
sudo zypper --gpg-auto-import-keys refresh
sudo zypper install -y antigravity
```

---

## Updating & Uninstalling

- **Update** (repository mode): `sudo dnf upgrade antigravity` (or re-run `install_local --install`).
- **Uninstall**: `sudo dnf remove antigravity` (or `sudo zypper remove antigravity`).

Uninstalling removes `/opt/google-antigravity`, `/usr/bin/antigravity`, `/usr/share/applications/antigravity.desktop`, and icons cleanly while leaving `~/.config/Antigravity/` and `~/.gemini/` untouched.
