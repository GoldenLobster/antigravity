"""GPG signing and verification utilities for RPM, APT, and Pacman repositories."""

from __future__ import annotations

import os
from pathlib import Path
import shutil
import subprocess
from typing import Optional


def _base_gpg_cmd(gpg_homedir: Optional[Path] = None) -> list[str]:
    gpg_bin = shutil.which("gpg")
    if not gpg_bin:
        raise RuntimeError("`gpg` not found in PATH; install gnupg2")
    cmd = [gpg_bin, "--batch", "--yes", "--no-tty"]
    if gpg_homedir is not None:
        cmd.extend(["--homedir", str(gpg_homedir)])
    return cmd


def gpg_detach_sign(
    input_path: Path,
    output_path: Path,
    *,
    key_id: str,
    armor: bool = True,
    gpg_homedir: Optional[Path] = None,
    passphrase: Optional[str] = None,
) -> Path:
    """Create a detached GPG signature for `input_path`."""
    cmd = _base_gpg_cmd(gpg_homedir)
    cmd.extend(["--local-user", key_id, "--digest-algo", "SHA256", "--pinentry-mode", "loopback"])
    if armor:
        cmd.append("--armor")
    if passphrase:
        cmd.extend(["--passphrase-fd", "0"])
    cmd.extend(["--detach-sign", "--output", str(output_path), str(input_path)])

    proc = subprocess.run(
        cmd,
        input=(passphrase + "\n") if passphrase else None,
        capture_output=True,
        text=True,
        check=False,
    )
    if proc.returncode != 0:
        raise RuntimeError(f"gpg --detach-sign failed: {proc.stderr}")
    return output_path


def gpg_clearsign(
    input_path: Path,
    output_path: Path,
    *,
    key_id: str,
    gpg_homedir: Optional[Path] = None,
    passphrase: Optional[str] = None,
) -> Path:
    """Create a GPG clearsigned file (used for APT `InRelease`)."""
    cmd = _base_gpg_cmd(gpg_homedir)
    cmd.extend(["--local-user", key_id, "--digest-algo", "SHA256", "--pinentry-mode", "loopback"])
    if passphrase:
        cmd.extend(["--passphrase-fd", "0"])
    cmd.extend(["--clearsign", "--output", str(output_path), str(input_path)])

    proc = subprocess.run(
        cmd,
        input=(passphrase + "\n") if passphrase else None,
        capture_output=True,
        text=True,
        check=False,
    )
    if proc.returncode != 0:
        raise RuntimeError(f"gpg --clearsign failed: {proc.stderr}")
    return output_path


def gpg_export_public_key(
    output_path: Path,
    *,
    key_id: str,
    armor: bool = True,
    gpg_homedir: Optional[Path] = None,
) -> Path:
    """Export the repository public GPG key for distribution to users."""
    output_path.parent.mkdir(parents=True, exist_ok=True)
    cmd = _base_gpg_cmd(gpg_homedir)
    if armor:
        cmd.append("--armor")
    cmd.extend(["--export", "--output", str(output_path), key_id])
    proc = subprocess.run(cmd, capture_output=True, text=True, check=False)
    if proc.returncode != 0 or not output_path.is_file() or output_path.stat().st_size == 0:
        raise RuntimeError(f"gpg --export failed for key {key_id!r}: {proc.stderr}")
    return output_path


def gpg_verify(
    signature_path: Path,
    data_path: Optional[Path] = None,
    *,
    gpg_homedir: Optional[Path] = None,
) -> bool:
    """Verify a detached or clearsigned GPG signature."""
    cmd = _base_gpg_cmd(gpg_homedir)
    cmd.extend(["--verify", str(signature_path)])
    if data_path is not None:
        cmd.append(str(data_path))
    proc = subprocess.run(cmd, capture_output=True, text=True, check=False)
    return proc.returncode == 0


def rpm_sign_package(
    rpm_path: Path,
    *,
    key_id: str,
    gpg_homedir: Optional[Path] = None,
    passphrase: Optional[str] = None,
) -> Path:
    """Sign an `.rpm` package header in-place using `rpmsign --addsign`."""
    rpmsign_bin = shutil.which("rpmsign")
    gpg_bin = shutil.which("gpg")
    if not rpmsign_bin:
        raise RuntimeError(
            "`rpmsign` not found in PATH; install `rpm-sign` (Fedora/RHEL) or `rpm` (Ubuntu/Debian)."
        )
    if not gpg_bin:
        raise RuntimeError("`gpg` not found in PATH; install gnupg2.")

    import tempfile

    env = dict(os.environ)
    if gpg_homedir is not None:
        env["GNUPGHOME"] = str(gpg_homedir)

    tmp_dir = Path(tempfile.mkdtemp(prefix="ag-rpmsign-"))
    os.chmod(tmp_dir, 0o700)
    try:
        pass_args = ""
        if passphrase:
            pass_file = tmp_dir / "passphrase"
            pass_file.write_text(passphrase, encoding="utf-8")
            os.chmod(pass_file, 0o600)
            pass_args = f"--pinentry-mode loopback --passphrase-file {pass_file}"
        else:
            pass_args = "--pinentry-mode loopback"

        sign_cmd = (
            f"{gpg_bin} --batch --no-verbose --no-armor {pass_args} "
            "--no-secmem-warning -u \"%{_gpg_name}\" "
            "-sbo %{__signature_filename} --digest-algo sha256 %{__plaintext_filename}"
        )
        cmd = [
            rpmsign_bin,
            "--define",
            f"_gpg_name {key_id}",
            "--define",
            f"__gpg {gpg_bin}",
            "--define",
            f"__gpg_sign_cmd {sign_cmd}",
            "--addsign",
            str(rpm_path),
        ]
        proc = subprocess.run(cmd, env=env, capture_output=True, text=True, check=False)
        if proc.returncode != 0:
            raise RuntimeError(
                f"rpmsign --addsign failed for {rpm_path.name}:\n{proc.stdout}\n{proc.stderr}"
            )
        return rpm_path
    finally:
        shutil.rmtree(tmp_dir, ignore_errors=True)


def rpm_verify_signature(rpm_path: Path, pubkey_asc: Path) -> bool:
    """Verify an `.rpm` OpenPGP signature against `pubkey_asc` using an isolated RPM DB."""
    rpm_bin = shutil.which("rpm")
    if not rpm_bin:
        raise RuntimeError("`rpm` not found in PATH")

    import tempfile

    with tempfile.TemporaryDirectory(prefix="ag-rpmverify-") as td:
        dbpath = Path(td) / "rpmdb"
        dbpath.mkdir()
        imp = subprocess.run(
            [rpm_bin, "--dbpath", str(dbpath), "--import", str(pubkey_asc)],
            capture_output=True,
            text=True,
            check=False,
        )
        if imp.returncode != 0:
            return False
        chk = subprocess.run(
            [rpm_bin, "--dbpath", str(dbpath), "-K", str(rpm_path)],
            capture_output=True,
            text=True,
            check=False,
        )
        return chk.returncode == 0 and "signatures OK" in chk.stdout


def generate_ephemeral_test_key(gpg_homedir: Path, name: str = "Linux Antigravity Test") -> str:
    """Generate a temporary non-passphrase RSA/Ed25519 GPG key inside `gpg_homedir` for tests."""
    gpg_homedir.mkdir(parents=True, exist_ok=True)
    os.chmod(gpg_homedir, 0o700)
    batch = f"""%echo Generating ephemeral test key
Key-Type: RSA
Key-Length: 2048
Name-Real: {name}
Name-Email: test@linux-antigravity.local
Expire-Date: 1d
%no-protection
%commit
"""
    cmd = _base_gpg_cmd(gpg_homedir) + ["--generate-key"]
    proc = subprocess.run(cmd, input=batch, capture_output=True, text=True, check=False)
    if proc.returncode != 0:
        raise RuntimeError(f"Failed to generate test GPG key: {proc.stderr}")

    list_cmd = _base_gpg_cmd(gpg_homedir) + ["--with-colons", "--list-secret-keys"]
    proc = subprocess.run(list_cmd, capture_output=True, text=True, check=True)
    for line in proc.stdout.splitlines():
        if line.startswith("fpr:"):
            return line.split(":")[9]
    raise RuntimeError("Could not extract fingerprint from generated test GPG key")
