"""scrcpy: montagem da linha de comando e leitura da versão."""
from __future__ import annotations

import re
from typing import List, Optional, Tuple

from mic_o.core.constants import MODE_MIC


def source_for_mode(mode: str) -> str:
    """Modo mic -> captura o microfone do celular; senão captura o áudio que o celular está tocando."""
    return "mic" if mode == MODE_MIC else "playback"


def build_args(serial: str, source: str, has_no_window: bool) -> List[str]:
    args = ["-s", serial, "--no-video"]
    if has_no_window:
        args.append("--no-window")
    args += ["--no-control", f"--audio-source={source}"]
    return args


def parse_version(text: str) -> Optional[Tuple[int, int]]:
    m = re.search(r"scrcpy\s+(\d+)\.(\d+)", text)
    return (int(m.group(1)), int(m.group(2))) if m else None
