"""Integração com o desktop (Linux): atalho no menu de aplicativos + ícones. Sem Qt."""
from __future__ import annotations

import os
import shutil
import subprocess
import sys
from pathlib import Path
from typing import List, Optional

from mic_o.core.constants import APP_ID, APP_NAME

ICONS_DIR = Path(__file__).resolve().parent.parent / "assets" / "icons"


def _data_home() -> Path:
    return Path(os.environ.get("XDG_DATA_HOME") or Path.home() / ".local" / "share")


def desktop_file_path() -> Path:
    return _data_home() / "applications" / f"{APP_ID}.desktop"


def _quote(path: str) -> str:
    return f'"{path}"' if " " in path else path


def detect_exec() -> str:
    """Comando que o menu de aplicativos deve executar."""
    argv0 = Path(sys.argv[0])
    if argv0.name in ("mic-o", "mic.o") and argv0.exists():
        return _quote(os.path.abspath(str(argv0)))
    found = shutil.which("mic-o")
    if found:
        return _quote(found)
    return f"{_quote(sys.executable)} -m mic_o"


def desktop_entry_text(exec_cmd: str) -> str:
    return (
        "[Desktop Entry]\n"
        "Type=Application\n"
        f"Name={APP_NAME}\n"
        "GenericName=Celular como microfone\n"
        "Comment=Use o celular Android como microfone virtual e saída de áudio do PC\n"
        f"Exec={exec_cmd}\n"
        f"Icon={APP_ID}\n"
        "Terminal=false\n"
        "Categories=AudioVideo;Audio;Utility;\n"
        "Keywords=microfone;celular;android;scrcpy;audio;mic;\n"
        f"StartupWMClass={APP_ID}\n"
    )


def _refresh_caches(data_home: Path) -> None:
    for cmd in (["update-desktop-database", str(data_home / "applications")],
                ["gtk-update-icon-cache", "-q", "-t", str(data_home / "icons" / "hicolor")]):
        if shutil.which(cmd[0]):
            try:
                subprocess.run(cmd, check=False, timeout=10,
                               stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            except (OSError, subprocess.SubprocessError):
                pass


def install_desktop_entry(exec_cmd: Optional[str] = None) -> List[Path]:
    """Instala ~/.local/share/applications/mic-o.desktop e os ícones do tema hicolor."""
    data_home = _data_home()
    written: List[Path] = []

    entry = desktop_file_path()
    entry.parent.mkdir(parents=True, exist_ok=True)
    entry.write_text(desktop_entry_text(exec_cmd or detect_exec()), encoding="utf-8")
    written.append(entry)

    src_root = ICONS_DIR / "hicolor"
    for icon in sorted(src_root.glob("*/apps/mic-o.png")):
        dest = data_home / "icons" / "hicolor" / icon.parent.parent.name / "apps" / icon.name
        dest.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(icon, dest)
        written.append(dest)

    _refresh_caches(data_home)
    return written


def uninstall_desktop_entry() -> List[Path]:
    data_home = _data_home()
    removed: List[Path] = []
    targets = [desktop_file_path()] + sorted((data_home / "icons" / "hicolor").glob("*/apps/mic-o.png"))
    for t in targets:
        try:
            t.unlink()
            removed.append(t)
        except OSError:
            pass
    _refresh_caches(data_home)
    return removed
