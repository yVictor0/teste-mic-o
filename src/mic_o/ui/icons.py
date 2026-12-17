"""Ícones do app (PNG em assets/icons): verde = microfone, azul = saída, cinza = desligado."""
from __future__ import annotations

from PySide6.QtGui import QIcon

from mic_o.core.constants import MODE_MIC, MODE_OFF, MODE_PLAYBACK
from mic_o.infra.desktop import ICONS_DIR

_FILES = {MODE_MIC: "mic-o.png", MODE_PLAYBACK: "mic-o-playback.png", MODE_OFF: "mic-o-off.png"}
_cache: dict = {}


def make_icon(mode: str) -> QIcon:
    if mode not in _cache:
        _cache[mode] = QIcon(str(ICONS_DIR / _FILES[mode]))
    return _cache[mode]
