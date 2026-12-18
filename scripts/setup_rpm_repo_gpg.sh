#!/usr/bin/env bash
# Helper to generate a dedicated GPG key for signing your GitHub-hosted RPM repository
# and print the exact GitHub Actions Secrets values to paste into Settings -> Secrets.
set -euo pipefail

NAME="${1:-Linux Antigravity Repo Signing Key}"
EMAIL="${2:-repo-signing@localhost}"
PASSPHRASE="${3:-}"

if ! command -v gpg >/dev/null 2>&1; then
  echo "Error: gpg is required (install gnupg2)." >&2
  exit 1
fi

GPG_HOME="$(mktemp -d /tmp/ag-keygen-XXXXXX)"
chmod 700 "$GPG_HOME"
trap 'rm -rf "$GPG_HOME"' EXIT

if [ -n "$PASSPHRASE" ]; then
  PASS_LINE="Passphrase: ${PASSPHRASE}"
else
  PASS_LINE="%no-protection"
fi

gpg --homedir "$GPG_HOME" --batch --generate-key <<EOF
Key-Type: RSA
Key-Length: 4096
Name-Real: ${NAME}
Name-Email: ${EMAIL}
Expire-Date: 2y
${PASS_LINE}
%commit
EOF

FPR="$(gpg --homedir "$GPG_HOME" --with-colons --list-secret-keys | awk -F: '/^fpr:/ {print $10; exit}')"

echo "========================================================================"
echo "Generated dedicated RPM repository GPG signing key"
echo "========================================================================"
echo
echo "1) Add Repository Variable (Settings -> Secrets and variables -> Actions -> Variables):"
echo "   ALLOW_BINARY_REDISTRIBUTION = true"
echo
echo "2) Add Repository Secrets (Settings -> Secrets and variables -> Actions -> Secrets):"
echo "   GPG_KEY_ID = ${FPR}"
if [ -n "$PASSPHRASE" ]; then
  echo "   GPG_PASSPHRASE = ${PASSPHRASE}"
else
  echo "   GPG_PASSPHRASE = (leave empty or omit — key generated without passphrase)"
fi
echo
echo "   GPG_PRIVATE_KEY (copy everything from BEGIN to END inclusive):"
echo "------------------------------------------------------------------------"
if [ -n "$PASSPHRASE" ]; then
  gpg --homedir "$GPG_HOME" --batch --pinentry-mode loopback --passphrase "$PASSPHRASE" --armor --export-secret-keys "$FPR"
else
  gpg --homedir "$GPG_HOME" --batch --armor --export-secret-keys "$FPR"
fi
echo "------------------------------------------------------------------------"
echo
echo "Temporary keyring ${GPG_HOME} will now be deleted."
