#!/bin/bash
# SPDX-License-Identifier: GPL-3.0-or-later
# Build without root, Docker, or modifications to Proton/Wine sources.
set -euo pipefail
source_dir=$(cd -- "$(dirname -- "$0")" && pwd)
output_dir=${1:-/workspace/ge-wine-dist}
mkdir -p "$output_dir"
output_dir=$(cd -- "$output_dir" && pwd)
build_dir=$(mktemp -d)
trap 'rm -rf -- "$build_dir"' EXIT
umu_commit=e2b203a1fdd2af9f35166f5713cb3f85d72587e2
git init --quiet "$build_dir/umu-source"
git -C "$build_dir/umu-source" fetch --quiet --depth 1 \
    https://github.com/Open-Wine-Components/umu-launcher.git "$umu_commit"
git -C "$build_dir/umu-source" checkout --quiet --detach FETCH_HEAD
test "$(git -C "$build_dir/umu-source" rev-parse HEAD)" = "$umu_commit"
stage="$build_dir/package"
install -Dm644 "$source_dir/ge_wine.py" "$stage/usr/lib/ge-wine/ge_wine.py"
install -m644 "$source_dir/ge_wine_markers.py" "$source_dir/ge_wine_icarus.py" "$source_dir/ge_wine_control.py" "$source_dir/ge_wine_retention.py" "$source_dir/ge_wine_overlay.py" "$source_dir/ge_wine_input.py" "$source_dir/ge_wine_export.py" "$source_dir/ge_wine_network.py" "$source_dir/ge_wine_dedup.py" "$source_dir/ge_speed.py" "$source_dir/ge_wine_logging.py" "$source_dir/ge_memory.py" "$source_dir/ge_wine_sessions.py" "$source_dir/ge_wine_desktop.py" "$stage/usr/lib/ge-wine/"
bash "$source_dir/build_speed.sh" "$stage/usr/lib/ge-wine/speed"
mkdir -p "$stage/usr/lib/ge-wine/backend" "$stage/DEBIAN" \
    "$stage/usr/share/doc/ge-wine" "$stage/usr/share/applications"
cp -R "$build_dir/umu-source/umu" "$stage/usr/lib/ge-wine/backend/"
rm -rf "$stage/usr/lib/ge-wine/backend/umu/umu-launcher"
find "$stage/usr/lib/ge-wine/backend" -type d -exec chmod 755 {} +
find "$stage/usr/lib/ge-wine/backend" -type f -exec chmod 644 {} +
install -Dm644 "$build_dir/umu-source/LICENSE" "$stage/usr/share/doc/ge-wine/UMU-LICENSE"
install -Dm644 "$source_dir/README-macos.md" "$stage/usr/share/doc/ge-wine/README-macos.md"
install -Dm644 "$source_dir/README.md" "$stage/usr/share/doc/ge-wine/README.md"
install -Dm644 "$source_dir/speed/ge_speed.c" "$stage/usr/share/doc/ge-wine/speed/ge_speed.c"
install -Dm644 "$source_dir/speed/ge_attach.c" "$stage/usr/share/doc/ge-wine/speed/ge_attach.c"
install -Dm644 "$source_dir/build_speed.sh" "$stage/usr/share/doc/ge-wine/build_speed.sh"
install -Dm644 "$source_dir/build_deb.sh" "$stage/usr/share/doc/ge-wine/build_deb.sh"
# Retain corresponding UMU source, build files and license for redistribution.
git -C "$build_dir/umu-source" archive --format=tar HEAD | gzip -n > \
    "$stage/usr/share/doc/ge-wine/umu-source.tar.gz"
printf '%s\n' "$umu_commit" > "$stage/usr/share/doc/ge-wine/umu-commit"
mkdir -p "$stage/usr/bin"
cat > "$stage/usr/bin/ge-wine" <<'EOF'
#!/bin/sh
exec /usr/bin/python3 /usr/lib/ge-wine/ge_wine.py "$@"
EOF
chmod 755 "$stage/usr/bin/ge-wine"
cat > "$stage/usr/bin/ge-memory" <<'EOF'
#!/bin/sh
exec /usr/bin/python3 /usr/lib/ge-wine/ge_memory.py "$@"
EOF
cat > "$stage/usr/share/applications/ge-memory.desktop" <<'EOF'
[Desktop Entry]
Type=Application
Name=GE-Memory
Comment=Nativer Linux-Speicherinspektor fuer GE-Wine
Exec=ge-memory
TryExec=ge-memory
Icon=applications-development
Terminal=false
Categories=Development;Debugger;
StartupNotify=false
EOF
cat > "$stage/usr/share/applications/ge-wine.desktop" <<'EOF'
[Desktop Entry]
Type=Application
Name=GE-Wine
Comment=Windows-Programme mit GE-Proton starten
Exec=ge-wine --gui %f
TryExec=ge-wine
Icon=application-x-executable
Terminal=false
Categories=Utility;Game;
MimeType=application/x-ms-dos-executable;application/vnd.microsoft.portable-executable;
StartupNotify=false
EOF
cat > "$stage/usr/share/applications/ge-wine-icarus-phoenix.desktop" <<'EOF'
[Desktop Entry]
Type=Application
Name=Icarus Phoenix (GE-Wine)
Comment=Icarus Phoenix mit GE-Proton starten
Exec=ge-wine --gui --profile icarus-phoenix %f
TryExec=ge-wine
Icon=applications-games
Terminal=false
Categories=Game;
StartupNotify=false
EOF
cat > "$stage/usr/share/applications/ge-wine-icarus-online.desktop" <<'EOF'
[Desktop Entry]
Type=Application
Name=Icarus Online VFUN (GE-Wine)
Comment=Icarus Online mit GE-Proton starten
Exec=ge-wine --gui --profile icarus-online %f
TryExec=ge-wine
Icon=applications-games
Terminal=false
Categories=Game;
StartupNotify=false
EOF
cat > "$stage/DEBIAN/control" <<'EOF'
Package: ge-wine
Version: 0.20.0
Architecture: amd64
Maintainer: GE-Wine contributors <ge-wine@example.invalid>
Section: utils
Priority: optional
Depends: systemd, util-linux, gdb, python3 (>= 3.12), python3-tk, python3-xlib, python3-urllib3 (>= 2.0), python3-truststore, ca-certificates, xz-utils, tar, libvulkan1, cabextract, unzip, wget
Conflicts: ge-wine-guard
Replaces: ge-wine-guard
Description: Desktop and command-line frontend for GE-Proton through UMU
 Includes a private UMU backend. GE-Proton and the Steam Linux Runtime
 are downloaded on first launch. A separate Wine installation is not needed.
 Includes the release guard, which remains after frontend removal/purge.
 Remove it explicitly with /var/lib/ge-wine-guard/uninstall.
EOF
# One download: postinst provisions an explicitly retained runtime outside dpkg's
# frontend file list. Its independent uninstaller is retained alongside it.
install -m644 "$source_dir/install_guard.py" "$stage/usr/lib/ge-wine/install_guard.py"
mkdir -p "$stage/usr/share/ge-wine/guard"
for component in ge_wine_guard.py ge_wine_control.py ge_wine_sessions.py guard-maintainer.sh guard-uninstall.sh ge-wine-guard.service; do
    install -m644 "$source_dir/$component" "$stage/usr/share/ge-wine/guard/$component"
done
cat > "$stage/usr/bin/ge-wine-guard" <<'EOF'
#!/bin/sh
exec /var/lib/ge-wine-guard/ge-wine-guard "$@"
EOF
cat > "$stage/DEBIAN/postinst" <<'EOF'
#!/bin/sh
set -eu
if [ "${1:-}" = configure ]; then
    /usr/bin/python3 /usr/lib/ge-wine/install_guard.py
fi
EOF
find "$stage" -type d -exec chmod 755 {} +
find "$stage" -type f -exec chmod 644 {} +
chmod 755 "$stage/usr/bin/ge-wine" "$stage/usr/bin/ge-memory" "$stage/usr/bin/ge-wine-guard" "$stage/DEBIAN/postinst"
dpkg-deb --root-owner-group --build "$stage" "$output_dir/ge-wine_0.20.0_amd64.deb"
(cd "$output_dir" && sha256sum ge-wine_0.20.0_amd64.deb > ge-wine_0.20.0_amd64.deb.sha256)
printf 'Package: %s/ge-wine_0.20.0_amd64.deb\n' "$output_dir"
