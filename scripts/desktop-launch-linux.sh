#!/usr/bin/env bash
set -euo pipefail
project_dir="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
support="${XDG_DATA_HOME:-$HOME/.local/share}/Agent001-Desktop"
mkdir -p "$support"
exec >>"$support/launch.log" 2>&1

if [[ -z "${DISPLAY:-}" && -z "${WAYLAND_DISPLAY:-}" ]]; then
  printf '%s\n' 'Grafik ish stoli (DISPLAY yoki WAYLAND_DISPLAY) topilmadi.' >&2
  exit 1
fi

progress_pid=
cleanup() {
  if [[ -n "$progress_pid" ]]; then
    kill "$progress_pid" 2>/dev/null || true
    wait "$progress_pid" 2>/dev/null || true
    progress_pid=
  fi
}
trap cleanup EXIT

cd "$project_dir"
export PATH="$support/bin:$HOME/.local/bin:/usr/local/bin:$PATH"
export PYTHONUTF8=1 PYTHONUNBUFFERED=1
export UV_PROJECT_ENVIRONMENT="$support/runtime"

if [[ ! -x "$UV_PROJECT_ENVIRONMENT/bin/python" ]]; then
  if command -v zenity >/dev/null 2>&1; then
    zenity --progress --pulsate --no-cancel --auto-close \
      --title="Agent001 ochilmoqda" \
      --text="Birinchi ochilishda kerakli qismlar yuklanadi. Internetga ulangan holda kuting..." \
      >/dev/null 2>&1 &
    progress_pid=$!
  elif command -v notify-send >/dev/null 2>&1; then
    notify-send "Agent001 ochilmoqda" "Birinchi ochilishda kerakli qismlar yuklanmoqda..." || true
  fi
fi

if ! command -v uv >/dev/null 2>&1; then
  setup="$(mktemp)"
  curl --fail --silent --show-error --location https://astral.sh/uv/0.13.6/install.sh -o "$setup"
  UV_INSTALL_DIR="$support/bin" UV_NO_MODIFY_PATH=1 sh "$setup"
  rm -f "$setup"
fi

uv sync --python 3.11 --frozen --no-install-project --no-dev --extra desktop --extra calls

if ! "$UV_PROJECT_ENVIRONMENT/bin/python" -c "import PyQt6.QtWebEngineWidgets, qtpy" >/dev/null 2>&1; then
  uv pip install --python "$UV_PROJECT_ENVIRONMENT/bin/python" \
    "PyQt6>=6.7,<6.13" "PyQt6-WebEngine>=6.7,<6.15" "qtpy>=2.4,<3"
fi

apps_dir="${XDG_DATA_HOME:-$HOME/.local/share}/applications"
mkdir -p "$apps_dir"
cat > "$apps_dir/agent001.desktop" <<EOF
[Desktop Entry]
Type=Application
Name=Agent001
Comment=Shaxsiy AI yordamchi
Exec=$project_dir/Agent001.sh
Icon=$project_dir/src/personal_agent/desktop/brand-mark.png
Terminal=false
Categories=Utility;Network;
EOF

export PYTHONPATH="$project_dir/src"
cleanup
exec "$UV_PROJECT_ENVIRONMENT/bin/python" -m personal_agent.cli desktop
