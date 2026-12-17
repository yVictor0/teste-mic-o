"""adb: listar celulares, parear e conectar por Wi-Fi."""
from __future__ import annotations

from typing import Callable, List

from mic_o.core.constants import ADDR_RE, CODE_RE
from mic_o.core.models import Device
from mic_o.core.parsers import parse_adb_devices

Runner = Callable[..., object]


class AdbService:
    def __init__(self, runner: Runner, log: Callable[[str], None]):
        self._run = runner
        self._log = log

    def list_devices(self, cb: Callable[[int, List[Device], str], None]) -> None:
        """cb(exit_code, devices, stderr)"""
        self._run("adb", ["devices", "-l"],
                  lambda c, o, e: cb(c, parse_adb_devices(o) if c == 0 else [], e), 10000, None)

    def pair(self, addr: str, code: str, cb: Callable[[bool, str], None]) -> None:
        """cb(ok, ip) — ip é o endereço sem a porta, quando ok."""
        addr, code = addr.strip(), code.strip()
        if not ADDR_RE.match(addr):
            self._log("Pareamento: informe IP:PORTA do pareamento (ex.: 192.168.0.15:37123).")
            cb(False, "")
            return
        if not CODE_RE.match(code):
            self._log("Pareamento: o código deve ter 6 dígitos.")
            cb(False, "")
            return
        self._log(f"Pareando com {addr}…")

        def done(c, out, err):
            text = (out + err).strip()
            self._log(f"adb pair: {text or c}")
            ok = "successfully paired" in text.lower()
            if ok:
                self._log("Pareado! Agora conecte usando o IP e a PORTA PRINCIPAL da tela de Depuração sem fio.")
            cb(ok, addr.rsplit(":", 1)[0] if ok else "")

        self._run("adb", ["pair", addr, code], done, 25000, None)

    def connect(self, addr: str, cb: Callable[[bool, str], None]) -> None:
        """cb(ok, addr_normalizado)"""
        addr = addr.strip()
        if addr and ":" not in addr:
            addr += ":5555"
        if not ADDR_RE.match(addr):
            self._log("Conexão: informe IP:PORTA (ex.: 192.168.0.15:41235).")
            cb(False, addr)
            return
        self._log(f"Conectando a {addr}…")

        def done(c, out, err):
            text = (out + err).strip()
            low = text.lower()
            self._log(f"adb connect: {text or c}")
            ok = "connected to" in low and "cannot" not in low and "failed" not in low
            if not ok:
                self._log("Falhou. A porta muda sempre que você liga/desliga a Depuração sem fio — "
                          "confira a tela do celular.")
            cb(ok, addr)

        self._run("adb", ["connect", addr], done, 15000, None)

    def disconnect(self, addr: str, cb: Callable[[], None]) -> None:
        addr = addr.strip()
        if not ADDR_RE.match(addr):
            self._log("Desconectar: informe IP:PORTA.")
            return

        def done(c, out, err):
            self._log(f"adb disconnect: {(out + err).strip()}")
            cb()

        self._run("adb", ["disconnect", addr], done, 8000, None)
