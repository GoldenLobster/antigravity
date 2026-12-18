# Setting Up an Automated Native RPM Repository on GitHub

This guide turns your fork/copy of `linux-antigravity` into a **fully automated, GPG-signed, \$0/month native RPM repository** using **GitHub Actions + GitHub Releases + GitHub Pages**.

Once configured (one-time ~2 minute setup), GitHub Actions automatically checks Google every 6 hours, builds and GPG-signs new `x86_64` and `aarch64` `.rpm` packages, uploads them to GitHub Releases, updates `repodata/` on GitHub Pages using RPM `xml:base` links, and makes updates available via `sudo dnf upgrade`.

> **Licensing Notice**: Google Antigravity is proprietary software without a public third-party binary redistribution license. Only enable `ALLOW_BINARY_REDISTRIBUTION=true` if you accept responsibility for your repository's hosting and redistribution compliance.

---

## One-Time Setup

### 1. Push this repository to GitHub

```bash
git add .
git commit -m "Initial Linux Antigravity packaging and automated RPM repository"
git branch -M main
git remote add origin https://github.com/<your-username>/<your-repo>.git
git push -u origin main
```

### 2. Enable GitHub Pages (GitHub Actions source)

In your GitHub repository:
1. Go to **Settings → Pages**.
2. Under **Build and deployment → Source**, select **GitHub Actions**.

### 3. Generate a dedicated GPG signing key

Run the included helper script locally:

```bash
./scripts/setup_rpm_repo_gpg.sh "My Antigravity RPM Repo" "you@example.com"
```

*(You can optionally pass a third argument for a passphrase, or omit it for a CI-only dedicated signing key.)*

### 4. Configure GitHub Actions Variable & Secrets

In **Settings → Secrets and variables → Actions**:

- **Variables tab → New repository variable**:
  - `ALLOW_BINARY_REDISTRIBUTION` = `true`
- **Secrets tab → New repository secret**:
  - `GPG_KEY_ID` = `<40-character fingerprint printed by setup_rpm_repo_gpg.sh>`
  - `GPG_PRIVATE_KEY` = `<entire -----BEGIN PGP PRIVATE KEY BLOCK----- ... -----END PGP PRIVATE KEY BLOCK----- block>`
  - `GPG_PASSPHRASE` = `<passphrase if you set one; leave unset if none>`

Also verify **Settings → Actions → General → Workflow permissions** allows **Read and write permissions** (or relies on the workflow's explicit `contents: write` / `pages: write` grants).

### 5. Trigger the initial build & publish

1. Go to **Actions → Scheduled Upstream Update**.
2. Click **Run workflow**.
3. Check **Force rebuild** (`true`) so the initial `2.42.0` RPMs are built, signed, uploaded to GitHub Releases, and deployed to GitHub Pages immediately.
4. Wait ~4–6 minutes for `check → build → test → publish → deploy-pages` to finish green.

After this first run, the 6-hour schedule handles every future Google Antigravity update automatically with zero manual intervention.

---

## Install & Update on Fedora / RHEL / Rocky / AlmaLinux / openSUSE

### Fedora / RHEL / Rocky / AlmaLinux

```bash
sudo curl -fsSL "https://<your-username>.github.io/<your-repo>/repo/antigravity.repo" \
  -o /etc/yum.repos.d/antigravity.repo
sudo dnf install -y antigravity
```

Future updates arrive automatically through normal system updates:

```bash
sudo dnf upgrade
```

### openSUSE

```bash
sudo zypper addrepo --refresh "https://<your-username>.github.io/<your-repo>/repo/antigravity.repo"
sudo zypper --gpg-auto-import-keys refresh
sudo zypper install -y antigravity
```

---

## How Storage & Signing Work Under the Hood

- **Signed RPM packages** (`rpmsign --addsign` + verified via `rpm -K`) are uploaded to **GitHub Releases** (2 GB/file free limit, zero git bloat).
- **Tiny RPM metadata** (`repo/rpm/{x86_64,aarch64}/repodata/*`, `repo/gpg-key.asc`, `repo/antigravity.repo`, totaling ~20 KB) is deployed to **GitHub Pages** with `<location xml:base="https://github.com/<user>/<repo>/releases/download/<tag>/" href="antigravity-...rpm"/>`.
- Both `gpgcheck=1` (RPM package signature) and `repo_gpgcheck=1` (`repomd.xml.asc` signature) are enforced out of the box.
