# Repository Signing Keys: Generation, Storage, Distribution, and Rotation

This guide covers GPG key management for maintainers operating a signed Linux Antigravity native package repository (`ALLOW_BINARY_REDISTRIBUTION=true`).

---

## 1. Generating a Dedicated Repository Signing Key

Generate an offline primary certification key and a dedicated signing subkey (2-year expiration):

```bash
gpg --full-generate-key
# Recommended: RSA 4096-bit (or ECC Curve25519 where all target distros support Ed25519)
# Real name: Linux Antigravity Repository Signing Key
# Email: security@linux-antigravity.org
# Expiration: 2y
```

Note the 40-character key fingerprint (`GPG_KEY_ID`):

```bash
gpg --list-secret-keys --keyid-format LONG
```

## 2. Storing Private Keys Securely in GitHub Actions

**Never commit private keys or passphrases to git.**

Export the ASCII-armored signing subkey and store it in GitHub Repository/Environment Secrets (preferably protected by a GitHub Environment with required reviewers):

```bash
gpg --armor --export-secret-subkeys <KEY_FINGERPRINT>
```

Configure these GitHub Secrets:
- `GPG_PRIVATE_KEY`: ASCII-armored secret subkey block
- `GPG_KEY_ID`: Full 40-character key fingerprint
- `GPG_PASSPHRASE`: Strong passphrase protecting the secret subkey

In `publish-packages.yml`, the key is imported into a temporary `mktemp -d` (`0700`) directory that is deleted via `trap 'rm -rf "$GPG_HOME"' EXIT` at job completion.

## 3. Distributing the Public Key

`scripts/publishing/publish_repositories.py` exports both:
- `gpg-key.asc` (ASCII-armored — used by DNF/Zypper `gpgkey=` and `pacman-key --add`)
- `gpg-key.gpg` (binary keyring — used directly by APT `Signed-By: /usr/share/keyrings/linux-antigravity.gpg`)

Always publish the full 40-character key fingerprint in the repository README, website, and release notes so users can independently verify downloaded keys.

## 4. Key Rotation & Emergency Revocation

1. **Planned rotation (90 days before expiration)**:
   - Extend expiration or generate a new signing subkey under the same primary key, OR publish a dual-key keyring (`gpg-key.asc` containing both old and new public keys) for at least one release cycle before switching `GPG_KEY_ID`.
2. **Compromise / Emergency revocation**:
   - Immediately publish the pre-generated revocation certificate (`gpg --gen-revoke`).
   - Rotate GitHub Secrets (`GPG_PRIVATE_KEY`, `GPG_KEY_ID`, `GPG_PASSPHRASE`).
   - Re-sign and atomically republish all repository metadata (`repomd.xml.asc`, `InRelease`, `Release.gpg`, `.db.sig`).
   - Post a security advisory instructing users to refresh their keyring.
