#!/usr/bin/env bash
# Instalador do mic.o (por usuário, sem sudo).
#   ./install.sh              instala
#   ./install.sh --uninstall  remove
set -euo pipefail

APP_DIR="${XDG_DATA_HOME:-$HOME/.local/share}/mic-o"
VENV="$APP_DIR/venv"
BIN_DIR="$HOME/.local/bin"
SRC_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"

say() { printf '\033[1;32m==>\033[0m %s\n' "$*"; }
warn() { printf '\033[1;33m!!\033[0m %s\n' "$*"; }

if [[ "${1:-}" == "--uninstall" ]]; then
    [[ -x "$VENV/bin/mic-o" ]] && "$VENV/bin/mic-o" --uninstall-desktop || true
    rm -f "$BIN_DIR/mic-o"
    rm -rf "$APP_DIR"
    say "mic.o removido. (A config em ~/.config/mic-o foi mantida.)"
    exit 0
fi

command -v python3 >/dev/null || { echo "python3 não encontrado."; exit 1; }
python3 -c 'import sys; sys.exit(sys.version_info < (3, 8))' || { echo "Precisa de Python 3.8+."; exit 1; }
python3 -c 'import venv, ensurepip' 2>/dev/null || {
    echo "Falta o módulo venv. No Ubuntu/Debian: sudo apt install python3-venv python3-pip"; exit 1; }

say "Criando ambiente virtual em $VENV"
mkdir -p "$APP_DIR"
# --system-site-packages: se o PySide6 da distro já estiver instalado, ele é reaproveitado.
python3 -m venv --system-site-packages "$VENV"

say "Instalando mic.o (e PySide6, se faltar)…"
"$VENV/bin/pip" install --quiet --upgrade pip
"$VENV/bin/pip" install --quiet --upgrade "$SRC_DIR"

say "Criando comando 'mic-o' em $BIN_DIR"
mkdir -p "$BIN_DIR"
ln -sf "$VENV/bin/mic-o" "$BIN_DIR/mic-o"

say "Criando atalho no menu de aplicativos (com ícone)"
"$VENV/bin/mic-o" --install-desktop

missing=()
for t in adb scrcpy pactl; do command -v "$t" >/dev/null || missing+=("$t"); done
if ((${#missing[@]})); then
    warn "Programas ausentes: ${missing[*]}"
    echo "   Arch/CachyOS : sudo pacman -S --needed android-tools scrcpy libpulse pipewire-pulse"
    echo "   Ubuntu/Debian: sudo apt install adb scrcpy pulseaudio-utils pipewire-pulse"
    echo "   Fedora       : sudo dnf install android-tools pulseaudio-utils pipewire-pulseaudio (+ scrcpy via copr)"
fi
case ":$PATH:" in *":$BIN_DIR:"*) ;; *) warn "Adicione $BIN_DIR ao seu PATH para usar o comando 'mic-o' no terminal." ;; esac

say "Pronto! Abra o 'mic.o' no menu de aplicativos ou rode: mic-o"
echo "   Para testar se tudo funciona neste PC: mic-o --selftest"
