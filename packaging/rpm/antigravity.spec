%global debug_package %{nil}
%global __strip /bin/true
%global __os_install_post %{nil}
%global _build_id_links none

# Do not export bundled Electron/Chromium/Vulkan shared libraries as system Provides
%global __provides_exclude_from ^/opt/google-antigravity/.*$
%global __requires_exclude ^(libffmpeg\.so.*|libvk_swiftshader\.so.*|libvulkan\.so\.1.*)$

%{!?upstream_version: %global upstream_version 2.42.0}
%{!?upstream_release: %global upstream_release 1}
%{!?upstream_build_id: %global upstream_build_id 6194469217894400}

Name:           antigravity
Version:        %{upstream_version}
Release:        %{upstream_release}%{?dist}
Summary:        Google Antigravity - Agentic Desktop Application (unofficial community package)
License:        Proprietary
URL:            https://antigravity.google
ExclusiveArch:  x86_64 aarch64
AutoReqProv:    no

Source0:        antigravity-staged.tar.gz

# Runtime shared library dependencies discovered from official ELF NEEDED headers
%if 0%{?suse_version}
Requires:       libgtk-3-0
Requires:       mozilla-nss
Requires:       mozilla-nspr
Requires:       libasound2
Requires:       libatk-1_0-0
Requires:       libatk-bridge-2_0-0
Requires:       libcups2
Requires:       libdbus-1-3
Requires:       libcairo2
Requires:       libpango-1_0-0
Requires:       libgbm1
Requires:       libxkbcommon0
Requires:       libX11-6
Requires:       libxcb1
Requires:       libXcomposite1
Requires:       libXdamage1
Requires:       libXext6
Requires:       libXfixes3
Requires:       libXrandr2
Requires:       libexpat1
Requires:       libudev1
Requires:       xdg-utils
%else
Requires:       gtk3
Requires:       nss
Requires:       nspr
Requires:       alsa-lib
Requires:       atk
Requires:       at-spi2-atk
Requires:       cups-libs
Requires:       dbus-libs
Requires:       cairo
Requires:       pango
Requires:       mesa-libgbm
Requires:       libxkbcommon
Requires:       libX11
Requires:       libxcb
Requires:       libXcomposite
Requires:       libXdamage
Requires:       libXext
Requires:       libXfixes
Requires:       libXrandr
Requires:       expat
Requires:       systemd-libs
Requires:       xdg-utils
%endif

%description
Community-maintained native Linux RPM package for the Google Antigravity desktop
application (upstream build %{upstream_version}-%{upstream_build_id}).

This package is unofficial and is not affiliated with, endorsed by, or
maintained by Google LLC. Google Antigravity is proprietary software governed by
the Google Terms of Service and Google Antigravity Additional Terms of Service
(https://antigravity.google/terms).

%prep
%setup -q -c -T -n %{name}-%{version}
tar -xzf %{SOURCE0} -C .

%build
# Prebuilt upstream binaries; no compilation required.

%install
rm -rf %{buildroot}
mkdir -p %{buildroot}
cp -a stage/* %{buildroot}/

%post
if command -v update-desktop-database >/dev/null 2>&1; then
    update-desktop-database -q /usr/share/applications || :
fi
if command -v gtk-update-icon-cache >/dev/null 2>&1; then
    gtk-update-icon-cache -q -t -f /usr/share/icons/hicolor || :
fi

%postun
if command -v update-desktop-database >/dev/null 2>&1; then
    update-desktop-database -q /usr/share/applications || :
fi
if command -v gtk-update-icon-cache >/dev/null 2>&1; then
    gtk-update-icon-cache -q -t -f /usr/share/icons/hicolor || :
fi

%files
%defattr(-,root,root,-)
/opt/google-antigravity
%attr(4755,root,root) /opt/google-antigravity/chrome-sandbox
%attr(0755,root,root) /usr/bin/antigravity
/usr/share/applications/antigravity.desktop
/usr/share/icons/hicolor/*/apps/antigravity.png
%license /usr/share/licenses/antigravity/NOTICE.txt

%changelog
* Fri Dec 18 2026 Linux Antigravity Contributors <maintainers@linux-antigravity.org> - 2.42.0-1
- Initial community-maintained RPM packaging for Google Antigravity 2.42.0
