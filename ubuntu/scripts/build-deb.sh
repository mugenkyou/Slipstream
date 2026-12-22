#!/usr/bin/env bash
# Build an installable Ubuntu .deb package under dist/ using dpkg-deb + fakeroot.
# Usage: ./scripts/build-deb.sh
set -euo pipefail

ROOT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$ROOT_DIR"

for tool in dpkg-deb fakeroot python3; do
  if ! command -v "$tool" >/dev/null 2>&1; then
    echo "Missing required packaging tool: $tool" >&2
    exit 1
  fi
done

VERSION="$(python3 -c 'import tomllib; print(tomllib.load(open("pyproject.toml","rb"))["project"]["version"])')"
ARCH="$(dpkg --print-architecture 2>/dev/null || echo amd64)"
PKG_NAME="slipstream-ubuntu"
STAGE="$(mktemp -d)"
trap 'rm -rf "$STAGE"' EXIT

mkdir -p "$STAGE/DEBIAN" \
         "$STAGE/opt/slipstream-ubuntu" \
         "$STAGE/usr/local/bin" \
         "$STAGE/usr/share/applications" \
         "$STAGE/usr/share/icons/hicolor/scalable/apps"

# Copy clean source tree (excluding local caches, venvs, git history, voice recordings)
cp -r src scripts pyproject.toml README.md "$STAGE/opt/slipstream-ubuntu/"
[[ -f LICENSE ]] && cp LICENSE "$STAGE/opt/slipstream-ubuntu/"
[[ -f THIRD_PARTY_NOTICES.md ]] && cp THIRD_PARTY_NOTICES.md "$STAGE/opt/slipstream-ubuntu/"
find "$STAGE/opt/slipstream-ubuntu" -type d -name "__pycache__" -exec rm -rf {} +

cat > "$STAGE/usr/local/bin/slipstream" <<'EOF'
#!/usr/bin/env bash
set -euo pipefail
VENV="/opt/slipstream-ubuntu/.venv"
if [[ ! -x "$VENV/bin/slipstream" ]]; then
  echo "Slipstream environment not initialized. Run: sudo dpkg-reconfigure slipstream-ubuntu" >&2
  exit 1
fi
exec "$VENV/bin/slipstream" "$@"
EOF
chmod 0755 "$STAGE/usr/local/bin/slipstream"

cp src/slipstream/gui/slipstream.svg "$STAGE/usr/share/icons/hicolor/scalable/apps/slipstream-ubuntu.svg"

cat > "$STAGE/usr/share/applications/slipstream-ubuntu.desktop" <<'EOF'
[Desktop Entry]
Version=1.0
Type=Application
Name=Slipstream
GenericName=AI Voice & Screen Agent
Comment=Model-agnostic voice and screen computer-use agent for Ubuntu (X11 & GNOME Wayland)
Exec=/usr/local/bin/slipstream gui
Icon=slipstream-ubuntu
Terminal=false
StartupNotify=true
Categories=Utility;Accessibility;Development;
Keywords=ai;agent;voice;slipstream;automation;ubuntu;
EOF

cat > "$STAGE/DEBIAN/control" <<EOF
Package: ${PKG_NAME}
Version: ${VERSION}
Section: utils
Priority: optional
Architecture: ${ARCH}
Maintainer: mugenkyou <https://github.com/mugenkyou/Slipstream/tree/main/ubuntu>
Depends: python3 (>= 3.11), python3-venv, python3-gi, gir1.2-atspi-2.0, at-spi2-core, pulseaudio-utils, xdg-utils, zenity, gnome-keyring, libsecret-1-0
Recommends: pkexec, xdotool, xclip, gir1.2-gstreamer-1.0, gstreamer1.0-pipewire, xdg-desktop-portal-gnome, speech-dispatcher, espeak-ng, gnome-shell-extension-appindicator
Description: Open-source voice and screen computer-use agent for Ubuntu Linux
 Model-agnostic desktop AI companion and computer-use agent built natively for
 Ubuntu Linux (X11 and GNOME Wayland) with AT-SPI2 Background mode, click-through
 Guide overlays, offline voice (faster-whisper + Kokoro TTS), Privacy Shield,
 Saved Workflows, and a multimodal MCP server.
EOF

cat > "$STAGE/DEBIAN/postinst" <<'EOF'
#!/usr/bin/env bash
set -euo pipefail
APP="/opt/slipstream-ubuntu"
echo "Setting up the Slipstream Python environment in $APP/.venv (downloads packages, may take a few minutes) ..."
GPU=0  # `slipstream setup gpu` was run in the version that is being replaced
if [[ -x "$APP/.venv/bin/pip" ]] && "$APP/.venv/bin/pip" show onnxruntime-gpu >/dev/null 2>&1; then GPU=1; fi
[[ -x "$APP/.venv/bin/python" ]] || python3 -m venv "$APP/.venv"
"$APP/.venv/bin/pip" install --quiet --upgrade pip
"$APP/.venv/bin/pip" install --quiet "$APP[gui]"
# An upgrade must replace the code of the version that was installed before
"$APP/.venv/bin/pip" install --quiet --force-reinstall --no-deps "$APP"
if [[ "$GPU" -eq 1 ]]; then
  echo "Setting up voice on the graphics card again ..."
  "$APP/.venv/bin/slipstream" setup gpu || echo "That did not work; voice runs on the processor. Try: sudo slipstream setup gpu"
fi
echo "Slipstream installed. Run 'slipstream doctor' or 'slipstream gui' as your normal user."
EOF
cat > "$STAGE/DEBIAN/postrm" <<'EOF'
#!/usr/bin/env bash
set -euo pipefail
# The Python environment was made by postinst, so dpkg does not know about it
case "${1:-}" in
  remove|purge) rm -rf /opt/slipstream-ubuntu ;;
esac
EOF
chmod 0755 "$STAGE/DEBIAN/postinst" "$STAGE/DEBIAN/postrm"

mkdir -p dist
OUT="dist/${PKG_NAME}_${VERSION}_${ARCH}.deb"
fakeroot dpkg-deb --build "$STAGE" "$OUT"
echo "Built: $OUT"
sha256sum "$OUT"
