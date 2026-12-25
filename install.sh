#!/usr/bin/env bash
set -euo pipefail

REPO_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
BIN_DIR="${HOME}/.local/bin"
APP_DIR="${HOME}/.local/share/applications"
ICON_DIR="${HOME}/.local/share/icons/hicolor/scalable/apps"

if [[ "${1:-}" == "--uninstall" ]]; then
  rm -f "${BIN_DIR}/lumirpc"
  rm -f "${APP_DIR}/lumirpc.desktop"
  rm -f "${ICON_DIR}/lumirpc.svg"
  echo "Uninstalled LumiRPC from user directories."
  echo "Your presets in ${XDG_CONFIG_HOME:-$HOME/.config}/lumirpc/ were preserved."
  exit 0
fi

# Verify Python + PyQt6 are available
if ! python3 -c "import PyQt6.QtWidgets, PyQt6.QtSvg, PyQt6.QtNetwork" 2>/dev/null; then
  echo "Error: PyQt6 is required." >&2
  echo "Install it via your distro package manager, e.g.:" >&2
  echo "  Arch / CachyOS: sudo pacman -S python-pyqt6" >&2
  echo "  Debian / Ubuntu: sudo apt install python3-pyqt6 python3-pyqt6.qtsvg" >&2
  echo "  Fedora: sudo dnf install python3-pyqt6" >&2
  exit 1
fi

mkdir -p "${BIN_DIR}" "${APP_DIR}" "${ICON_DIR}"

cat > "${BIN_DIR}/lumirpc" <<EOF
#!/usr/bin/env bash
export PYTHONPATH="${REPO_DIR}\${PYTHONPATH:+:\$PYTHONPATH}"
exec python3 -m lumirpc "\$@"
EOF
chmod +x "${BIN_DIR}/lumirpc"

sed "s|^Exec=lumirpc$|Exec=${BIN_DIR}/lumirpc|" \
  "${REPO_DIR}/packaging/lumirpc.desktop" > "${APP_DIR}/lumirpc.desktop"
cp "${REPO_DIR}/assets/lumirpc.svg" "${ICON_DIR}/lumirpc.svg"

if command -v update-desktop-database >/dev/null 2>&1; then
  update-desktop-database "${APP_DIR}" 2>/dev/null || true
fi
if command -v gtk-update-icon-cache >/dev/null 2>&1; then
  gtk-update-icon-cache -f -t "${HOME}/.local/share/icons/hicolor" 2>/dev/null || true
fi

echo "Installed LumiRPC!"
echo "  Launcher : ${BIN_DIR}/lumirpc"
echo "  Desktop  : ${APP_DIR}/lumirpc.desktop"
echo "  Icon     : ${ICON_DIR}/lumirpc.svg"
echo ""
echo "Make sure ${BIN_DIR} is in your PATH, then run: lumirpc"
