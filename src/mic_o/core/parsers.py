"""Parsers da saída de texto do adb e do pactl (funções puras, fáceis de testar)."""
from __future__ import annotations

import re
from typing import List, Tuple

from .constants import STATE_HINT
from .models import Device, SinkInput


def parse_adb_devices(text: str) -> List[Device]:
    devices = []
    for line in text.splitlines():
        line = line.strip()
        if not line or line.startswith("*") or line.lower().startswith("list of devices"):
            continue
        parts = line.split(None, 1)
        if len(parts) < 2:
            continue
        serial, rest = parts
        m = re.search(r"\b(usb|product|model|device|transport_id):", rest)
        state = (rest[:m.start()] if m else rest).strip()
        info = dict(re.findall(r"(\w+):(\S+)", rest))
        model = info.get("model", "").replace("_", " ") or "Android"
        label = f"{model} — {serial}"
        if state != "device":
            label += f"  [{STATE_HINT.get(state, state)}]"
        devices.append(Device(serial=serial, model=model, state=state, label=label))
    return devices


def parse_pactl_short(text: str) -> List[Tuple[str, str]]:
    """`pactl list short sinks|sources` -> [(id, nome), ...]"""
    res = []
    for line in text.splitlines():
        cols = line.split("\t")
        if len(cols) >= 2:
            res.append((cols[0], cols[1]))
    return res


def parse_sink_inputs(text: str) -> List[SinkInput]:
    res = []
    for block in re.split(r"(?m)^Sink Input #", text)[1:]:
        m = re.match(r"(\d+)", block)
        if not m:
            continue
        pid = re.search(r'application\.process\.id = "(\d+)"', block)
        name = re.search(r'application\.name = "([^"]*)"', block)
        binary = re.search(r'application\.process\.binary = "([^"]*)"', block)
        res.append(SinkInput(
            id=int(m.group(1)),
            pid=int(pid.group(1)) if pid else None,
            name=name.group(1) if name else "",
            binary=binary.group(1) if binary else "",
        ))
    return res
