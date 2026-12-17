"""Autoteste: confere ferramentas, servidor de áudio, microfone virtual e se o áudio realmente flui.

Sem Qt. Tudo que toca o sistema é injetado (`run`, `which`, `loopback`), então a lógica é testável
com dublês. O uso real está em `mic-o --selftest` e na aba "Diagnóstico".
"""
from __future__ import annotations

import array
import asyncio
import math
import os
import re
import shutil
import signal
import subprocess
import tempfile
import time
import wave
from dataclasses import dataclass
from typing import Callable, List, Optional, Tuple

from mic_o.core.constants import REQUIRED_TOOLS, SINK_NAME, SOURCE_NAME
from mic_o.core.parsers import parse_adb_devices, parse_pactl_short
from mic_o.services import scrcpy as scrcpy_svc
from mic_o.services.receiver import PhoneReceiver
from mic_o.services.ws import stream_pcm
from mic_o.services.audio import AudioService

OK, WARN, FAIL, SKIP = "ok", "warn", "fail", "skip"
SYMBOL = {OK: "✔", WARN: "!", FAIL: "✘", SKIP: "–"}

# run(program, args, timeout_s, env_extra) -> (exit_code, stdout, stderr)
SyncRun = Callable[..., Tuple[int, str, str]]


@dataclass
class Check:
    name: str
    status: str
    detail: str = ""


# ---------------------------------------------------------------------------
# Implementações reais (usadas fora dos testes)
# ---------------------------------------------------------------------------
def real_run(program: str, args, timeout_s: float = 10, env_extra=None) -> Tuple[int, str, str]:
    env = dict(os.environ)
    env.update(env_extra or {})
    try:
        p = subprocess.run([program, *args], capture_output=True, text=True,
                           timeout=timeout_s, env=env)
        return p.returncode, p.stdout, p.stderr
    except FileNotFoundError:
        return -2, "", f"não foi possível iniciar '{program}'"
    except subprocess.TimeoutExpired:
        return -1, "", "timeout"


def tone_pcm(seconds: float = 1.2, freq: float = 440.0, rate: int = 48000) -> bytes:
    n = int(seconds * rate)
    return array.array("h", (int(0.5 * 32767 * math.sin(2 * math.pi * freq * i / rate))
                             for i in range(n))).tobytes()


def _make_tone(path: str, seconds: float = 1.2, freq: float = 440.0, rate: int = 48000) -> None:
    with wave.open(path, "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(rate)
        w.writeframes(tone_pcm(seconds, freq, rate))


def rms_of_wav_bytes(data: bytes) -> float:
    """RMS (0..32767) de um WAV s16le; tolera cabeçalho incompleto (gravação interrompida)."""
    idx = data.find(b"data")
    pcm = data[idx + 8:] if idx >= 0 else data[44:]
    pcm = pcm[: len(pcm) // 2 * 2]
    if not pcm:
        return 0.0
    samples = array.array("h")
    samples.frombytes(pcm)
    return math.sqrt(sum(s * s for s in samples) / len(samples))


def record_while(source: str, action: Callable[[], Optional[str]]) -> Tuple[bool, str]:
    """Grava do `source` enquanto `action()` toca algo. action devolve None se ok ou uma mensagem de erro."""
    if shutil.which("parecord") is None:
        return False, "'parecord' não encontrado (pacote libpulse / pulseaudio-utils)"
    with tempfile.TemporaryDirectory() as tmp:
        rec = os.path.join(tmp, "rec.wav")
        recorder = subprocess.Popen(
            ["parecord", f"--device={source}", "--file-format=wav", "--format=s16le",
             "--channels=1", "--rate=48000", rec],
            stdout=subprocess.DEVNULL, stderr=subprocess.PIPE)
        try:
            time.sleep(0.4)
            err = action()
            time.sleep(0.5)
        finally:
            recorder.send_signal(signal.SIGINT)
            try:
                recorder.wait(timeout=4)
            except subprocess.TimeoutExpired:
                recorder.kill()
        if err:
            return False, err
        try:
            with open(rec, "rb") as f:
                rms = rms_of_wav_bytes(f.read())
        except OSError:
            return False, "não foi possível ler a gravação"
    if rms > 500:
        return True, f"sinal recebido no microfone virtual (RMS {rms:.0f})"
    return False, f"silêncio no microfone virtual (RMS {rms:.0f})"


def real_loopback(sink: str, source: str) -> Tuple[bool, str]:
    """Toca um tom no sink virtual (paplay) e confere se chegou no microfone virtual."""
    if shutil.which("paplay") is None:
        return False, "'paplay' não encontrado (pacote libpulse / pulseaudio-utils)"
    with tempfile.TemporaryDirectory() as tmp:
        tone = os.path.join(tmp, "tone.wav")
        _make_tone(tone)

        def play() -> Optional[str]:
            p = subprocess.run(["paplay", f"--device={sink}", tone], capture_output=True, text=True, timeout=10)
            return None if p.returncode == 0 else f"paplay falhou: {p.stderr.strip()}"

        return record_while(source, play)


def real_app_loopback(sink: str, source: str) -> Tuple[bool, str]:
    """Caminho do app: cliente de teste -> receptor WebSocket (PIN) -> pacat -> sink -> microfone virtual."""
    if shutil.which("pacat") is None:
        return False, "'pacat' não encontrado (pacote libpulse / pulseaudio-utils)"
    pin = "123456"
    rx = PhoneReceiver(pin=pin, port=0, host="127.0.0.1", sink_name=sink, fail_delay=0)
    try:
        rx.start()
    except OSError as e:
        return False, f"não consegui abrir o receptor: {e}"
    pcm = tone_pcm(1.2, 440.0, 16000)

    def send() -> Optional[str]:
        try:
            reply = asyncio.run(stream_pcm("127.0.0.1", rx.port, pin, pcm, rate=16000, name="autoteste"))
        except Exception as e:  # noqa: BLE001
            return f"cliente de teste falhou: {e}"
        return None if reply.get("type") == "ok" else f"receptor recusou: {reply}"

    try:
        ok, detail = record_while(source, send)
    finally:
        rx.stop()
    return ok, detail


# ---------------------------------------------------------------------------
# Diagnóstico
# ---------------------------------------------------------------------------
class Diagnostics:
    def __init__(self, run: SyncRun = real_run, which=shutil.which,
                 loopback: Callable[[str, str], Tuple[bool, str]] = real_loopback,
                 app_loopback: Callable[[str, str], Tuple[bool, str]] = real_app_loopback):
        self._run = run
        self._which = which
        self._loopback = loopback
        self._app_loopback = app_loopback
        self.checks: List[Check] = []
        self._audio: Optional[AudioService] = None

    # runner no formato de callback esperado pelo AudioService
    def _cb_runner(self, program, args, callback, timeout_ms=8000, env=None):
        callback(*self._run(program, list(args), timeout_ms / 1000, env))

    def _add(self, name: str, status: str, detail: str = "") -> Check:
        c = Check(name, status, detail)
        self.checks.append(c)
        return c

    # ----------------------------------------------------------------- etapas
    def check_tools(self) -> None:
        for tool in REQUIRED_TOOLS:
            path = self._which(tool)
            self._add(f"Programa '{tool}'", OK if path else FAIL,
                      path or "não encontrado — veja a aba Ajuda → Instalar as dependências")
        for tool in ("paplay", "parecord", "pacat"):
            path = self._which(tool)
            self._add(f"Programa '{tool}' (teste de áudio)", OK if path else WARN,
                      path or "ausente — o teste de loopback será pulado")

    def check_scrcpy(self) -> None:
        if not self._which("scrcpy"):
            self._add("Versão do scrcpy", SKIP, "scrcpy ausente")
            return
        code, out, err = self._run("scrcpy", ["--version"], 5, None)
        text = (out + err).strip()
        ver = scrcpy_svc.parse_version(text)
        if ver is None:
            self._add("Versão do scrcpy", WARN, "não consegui ler a versão")
        elif ver[0] < 2:
            self._add("Versão do scrcpy", FAIL, f"{ver[0]}.{ver[1]} — precisa de 2.0+ (versões 1.x não têm áudio)")
        else:
            self._add("Versão do scrcpy", OK, f"{ver[0]}.{ver[1]}")
        _, hout, herr = self._run("scrcpy", ["--help"], 8, None)
        has = "--audio-source" in (hout + herr)
        self._add("scrcpy com suporte a áudio", OK if has else FAIL,
                  "opção --audio-source disponível" if has else "opção --audio-source ausente")

    def check_audio_server(self) -> bool:
        if not self._which("pactl"):
            self._add("Servidor de áudio", SKIP, "pactl ausente")
            return False
        code, out, err = self._run("pactl", ["info"], 8, {"LC_ALL": "C", "LANG": "C"})
        if code != 0:
            self._add("Servidor de áudio", FAIL,
                      f"pactl não conseguiu falar com o servidor: {err.strip() or code}")
            return False
        m = re.search(r"(?m)^Server Name:\s*(.+)$", out)
        self._add("Servidor de áudio", OK, m.group(1).strip() if m else "respondendo")
        return True

    def check_virtual_mic(self) -> bool:
        self._audio = AudioService(self._cb_runner, lambda msg: None)
        result: list = []
        self._audio.ensure_virtual_mic(lambda ok, created: result.append((ok, created)))
        ok, created = result[0] if result else (False, False)
        if not ok:
            self._add("Criar/reaproveitar microfone virtual", FAIL,
                      "pactl não conseguiu criar o sink/fonte virtual")
            return False
        self._add("Criar/reaproveitar microfone virtual", OK,
                  "criado agora" if created else "já existia — reaproveitado")
        # confirma que realmente aparecem na lista
        _, sinks, _ = self._run("pactl", ["list", "short", "sinks"], 8, {"LC_ALL": "C"})
        _, sources, _ = self._run("pactl", ["list", "short", "sources"], 8, {"LC_ALL": "C"})
        has_sink = SINK_NAME in {n for _, n in parse_pactl_short(sinks)}
        has_src = SOURCE_NAME in {n for _, n in parse_pactl_short(sources)}
        self._add(f"Sink '{SINK_NAME}' listado", OK if has_sink else FAIL)
        self._add(f"Microfone '{SOURCE_NAME}' listado", OK if has_src else FAIL)
        return has_sink and has_src

    def check_loopback(self) -> None:
        if not (self._which("paplay") and self._which("parecord")):
            self._add("Áudio flui até o microfone virtual", SKIP, "paplay/parecord ausentes")
            return
        ok, detail = self._loopback(SINK_NAME, SOURCE_NAME)
        self._add("Áudio flui até o microfone virtual", OK if ok else FAIL, detail)

    def check_app_path(self) -> None:
        name = "Caminho do app (PC recebe → microfone virtual)"
        if not (self._which("parecord") and self._which("pacat")):
            self._add(name, SKIP, "pacat/parecord ausentes")
            return
        ok, detail = self._app_loopback(SINK_NAME, SOURCE_NAME)
        self._add(name, OK if ok else FAIL, detail)

    def check_adb(self) -> None:
        if not self._which("adb"):
            self._add("Celulares (adb)", SKIP, "adb ausente")
            return
        code, out, err = self._run("adb", ["devices", "-l"], 10, None)
        if code != 0:
            self._add("Celulares (adb)", FAIL, err.strip() or f"código {code}")
            return
        devs = parse_adb_devices(out)
        ready = [d for d in devs if d.state == "device"]
        if not devs:
            self._add("Celulares (adb)", WARN, "nenhum celular conectado (USB ou aba Conexão Wi-Fi)")
            return
        if not ready:
            self._add("Celulares (adb)", WARN, "; ".join(d.label for d in devs))
            return
        self._add("Celulares (adb)", OK, f"{len(ready)} pronto(s): " + ", ".join(d.model for d in ready))
        for d in ready[:1]:
            _, ver, _ = self._run("adb", ["-s", d.serial, "shell", "getprop", "ro.build.version.release"], 8, None)
            m = re.match(r"\s*(\d+)", ver or "")
            if not m:
                continue
            major = int(m.group(1))
            if major < 11:
                self._add(f"Android {major} ({d.model})", FAIL, "o modo Microfone exige Android 11+")
            elif major < 13:
                self._add(f"Android {major} ({d.model})", OK,
                          "Microfone ok; Saída de Áudio usará o modo 'output' (playback exige Android 13+)")
            else:
                self._add(f"Android {major} ({d.model})", OK, "Microfone e Saída de Áudio suportados")

    def cleanup(self) -> None:
        if self._audio is None or not self._audio.owned_modules:
            return
        n = len(self._audio.owned_modules)
        self._audio.unload_owned(lambda prog, args: self._run(prog, args, 8, None))
        self._add("Limpeza", OK, f"{n} módulo(s) criados pelo teste foram removidos")

    # ------------------------------------------------------------------ total
    def run_all(self) -> List[Check]:
        self.checks = []
        self.check_tools()
        self.check_scrcpy()
        audio_ok = self.check_audio_server()
        if audio_ok and self.check_virtual_mic():
            self.check_loopback()
            self.check_app_path()
        elif audio_ok:
            self._add("Áudio flui até o microfone virtual", SKIP, "microfone virtual indisponível")
        self.check_adb()
        self.cleanup()
        return self.checks

    @property
    def failed(self) -> bool:
        return any(c.status == FAIL for c in self.checks)


def format_report(checks: List[Check]) -> str:
    lines = ["mic.o — diagnóstico", "=" * 40]
    for c in checks:
        lines.append(f" {SYMBOL[c.status]} {c.name}" + (f" — {c.detail}" if c.detail else ""))
    fails = sum(c.status == FAIL for c in checks)
    warns = sum(c.status == WARN for c in checks)
    lines.append("=" * 40)
    if fails:
        lines.append(f"RESULTADO: {fails} falha(s), {warns} aviso(s). Corrija os itens com ✘.")
    elif warns:
        lines.append(f"RESULTADO: tudo certo no PC, {warns} aviso(s) (veja os itens com !).")
    else:
        lines.append("RESULTADO: tudo funcionando ✔")
    return "\n".join(lines)


def run_selftest() -> int:
    diag = Diagnostics()
    checks = diag.run_all()
    print(format_report(checks))
    return 1 if diag.failed else 0
