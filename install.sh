#!/usr/bin/env bash
set -euo pipefail

REPO_SLUG="${LUMIRPC_REPO:-lunagoat/LumiRPC}"
DATA_DIR="${XDG_DATA_HOME:-$HOME/.local/share}/lumirpc"
BIN_DIR="${HOME}/.local/bin"
APP_DIR="${HOME}/.local/share/applications"
ICON_DIR="${HOME}/.local/share/icons/hicolor/scalable/apps"

if [[ "${1:-}" == "--uninstall" ]]; then
  rm -f "${BIN_DIR}/lumirpc"
  rm -f "${APP_DIR}/lumirpc.desktop"
  rm -f "${ICON_DIR}/lumirpc.svg"
  rm -rf "${DATA_DIR}"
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

# Detect whether we are running from a local git checkout or piped via curl/gh
SCRIPT_PATH="${BASH_SOURCE[0]:-}"
LOCAL_DIR=""
if [[ -n "${SCRIPT_PATH}" && -f "${SCRIPT_PATH}" ]]; then
  CANDIDATE_DIR="$(cd "$(dirname "${SCRIPT_PATH}")" && pwd)"
  if [[ -d "${CANDIDATE_DIR}/lumirpc" && -f "${CANDIDATE_DIR}/packaging/lumirpc.desktop" ]]; then
    LOCAL_DIR="${CANDIDATE_DIR}"
  fi
fi

if [[ -n "${LOCAL_DIR}" ]]; then
  INSTALL_DIR="${LOCAL_DIR}"
else
  if [[ -d "${DATA_DIR}/.git" ]]; then
    echo "Updating existing LumiRPC install in ${DATA_DIR}..."
    git -C "${DATA_DIR}" pull --ff-only
  else
    mkdir -p "$(dirname "${DATA_DIR}")"
    rm -rf "${DATA_DIR}"
    echo "Cloning ${REPO_SLUG} into ${DATA_DIR}..."
    if git clone --depth 1 "git@github.com:${REPO_SLUG}.git" "${DATA_DIR}" 2>/dev/null; then
      :
    elif command -v gh >/dev/null 2>&1 && gh repo clone "${REPO_SLUG}" "${DATA_DIR}" -- --depth 1 2>/dev/null; then
      :
    else
      git clone --depth 1 "https://github.com/${REPO_SLUG}.git" "${DATA_DIR}"
    fi
  fi
  INSTALL_DIR="${DATA_DIR}"
fi

mkdir -p "${BIN_DIR}" "${APP_DIR}" "${ICON_DIR}"

cat > "${BIN_DIR}/lumirpc" <<EOF
#!/usr/bin/env bash
export PYTHONPATH="${INSTALL_DIR}\${PYTHONPATH:+:\$PYTHONPATH}"
exec python3 -m lumirpc "\$@"
EOF
chmod +x "${BIN_DIR}/lumirpc"

sed "s|^Exec=lumirpc$|Exec=${BIN_DIR}/lumirpc|" \
  "${INSTALL_DIR}/packaging/lumirpc.desktop" > "${APP_DIR}/lumirpc.desktop"
cp "${INSTALL_DIR}/assets/lumirpc.svg" "${ICON_DIR}/lumirpc.svg"

if command -v update-desktop-database >/dev/null 2>&1; then
  update-desktop-database "${APP_DIR}" 2>/dev/null || true
fi
if command -v gtk-update-icon-cache >/dev/null 2>&1; then
  gtk-update-icon-cache -f -t "${HOME}/.local/share/icons/hicolor" 2>/dev/null || true
fi

echo "Installed LumiRPC!"
echo "  Source   : ${INSTALL_DIR}"
echo "  Launcher : ${BIN_DIR}/lumirpc"
echo "  Desktop  : ${APP_DIR}/lumirpc.desktop"
echo "  Icon     : ${ICON_DIR}/lumirpc.svg"
echo ""
if [[ ":${PATH}:" != *":${BIN_DIR}:"* ]]; then
  echo "Note: add ${BIN_DIR} to your PATH to run 'lumirpc' directly."
fi
echo "Run: lumirpc"
