# Open Build Service (OBS) Integration

## Public `build.opensuse.org` Policy vs. Private OBS

During our infrastructure investigation we confirmed two key constraints of the public openSUSE Open Build Service (`https://build.opensuse.org`):

1. **Redistribution & Proprietary Policy**: Public `build.opensuse.org` build workers and mirror infrastructure are provided for open-source and legally redistributable software. Uploading proprietary Google Antigravity binaries without an explicit redistribution grant violates public OBS guidelines.
2. **Confidentiality**: All sources and build recipes hosted on `build.opensuse.org` are public.

Because Google Antigravity is proprietary software without a public binary redistribution license, **we do not push proprietary binaries to `build.opensuse.org`**.

Instead, Linux Antigravity provides complete OBS integration (`packaging/obs/_meta.xml`, `packaging/obs/_service`, `scripts/publishing/obs_sync.py`) targeting **private self-hosted OBS appliances** or **authorized OBS projects**:

## Configured OBS Targets (`packaging/obs/_meta.xml`)

- `Fedora_41`, `Fedora_42` (`x86_64`, `aarch64`)
- `openSUSE_Tumbleweed`, `openSUSE_Leap_15.6` (`x86_64`, `aarch64`)
- `Debian_12`, `xUbuntu_24.04` (`x86_64`, `aarch64`)
- `Arch_Extra` (`x86_64`)

## Required Secrets & Variables for OBS Sync

Configure the following in GitHub Actions (never commit credentials):

- Repository Variable `ALLOW_BINARY_REDISTRIBUTION`: `true` (explicit authorization gate)
- Repository Variable `OBS_API_URL`: e.g. `https://obs.internal.example.org`
- Repository Variable `OBS_PROJECT`: e.g. `home:linux-antigravity:antigravity`
- Repository Secret `OBS_USER`: OBS service account username
- Repository Secret `OBS_PASSWORD`: OBS service account token/password

## Running OBS Source Preparation Locally

```bash
python3 -m scripts.publishing.obs_sync \
  --output-dir out/obs-pkg \
  --version 2.42.0 \
  --build-id 6194469217894400
```

Add `--staged-tarball path/to/antigravity-staged.tar.gz --allow-binary-redistribution --push` only when pushing to an authorized/private OBS instance with `osc` configured.
