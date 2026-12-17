"""Modelos de dados simples."""
from __future__ import annotations

from dataclasses import dataclass
from typing import Optional


@dataclass(frozen=True)
class Device:
    """Um celular visto pelo `adb devices -l`."""
    serial: str
    model: str
    state: str
    label: str


@dataclass(frozen=True)
class SinkInput:
    """Um stream de reprodução do PulseAudio/PipeWire."""
    id: int
    pid: Optional[int]
    name: str
    binary: str
