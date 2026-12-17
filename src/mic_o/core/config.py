"""Persistência em disco: configuração do usuário e estado do scrcpy em execução."""
from __future__ import annotations

import json
import os
import shutil
import signal
from pathlib import Path
from typing import Optional

from .constants import APP_ID, LEGACY_APP_ID


def _config_home() -> Path:
    return Path(os.environ.get("XDG_CONFIG_HOME") or Path.home() / ".config")


class ConfigStore:
    """Lê/grava `config.json` e `state.json` em ~/.config/mic-o/."""

    def __init__(self, directory: Optional[Path] = None):
        self.dir = Path(directory) if directory else _config_home() / APP_ID
        self.config_path = self.dir / "config.json"
        self.state_path = self.dir / "state.json"

    # ------------------------------------------------------------- config
    def load(self) -> dict:
        try:
            return json.loads(self.config_path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return {}

    def save(self, cfg: dict) -> None:
        try:
            self.dir.mkdir(parents=True, exist_ok=True)
            tmp = self.config_path.with_suffix(".tmp")
            tmp.write_text(json.dumps(cfg, indent=2, ensure_ascii=False), encoding="utf-8")
            tmp.replace(self.config_path)
        except OSError:
            pass

    def migrate_legacy(self) -> bool:
        """Copia a config do nome antigo (android-audio-bridge) se ainda não existir a nova."""
        legacy = _config_home() / LEGACY_APP_ID / "config.json"
        if self.config_path.exists() or not legacy.exists():
            return False
        try:
            self.dir.mkdir(parents=True, exist_ok=True)
            shutil.copy2(legacy, self.config_path)
            return True
        except OSError:
            return False

    # -------------------------------------------------------------- estado
    def write_state(self, pid: int, mode: str, serial: str) -> None:
        try:
            self.dir.mkdir(parents=True, exist_ok=True)
            self.state_path.write_text(
                json.dumps({"pid": pid, "mode": mode, "serial": serial}), encoding="utf-8")
        except OSError:
            pass

    def remove_state(self) -> None:
        try:
            self.state_path.unlink(missing_ok=True)
        except OSError:
            pass

    def kill_from_state_file(self) -> bool:
        """`--stop` sem GUI aberta: encerra o scrcpy registrado no state.json."""
        try:
            pid = int(json.loads(self.state_path.read_text(encoding="utf-8"))["pid"])
            cmdline = Path(f"/proc/{pid}/cmdline").read_bytes()
            if b"scrcpy" in cmdline:
                os.kill(pid, signal.SIGTERM)
                self.state_path.unlink(missing_ok=True)
                return True
        except (OSError, ValueError, KeyError):
            pass
        return False
