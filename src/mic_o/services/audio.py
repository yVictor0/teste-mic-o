"""Áudio: microfone virtual, saída padrão e roteamento de streams (via pactl)."""
from __future__ import annotations

import re
from typing import Callable, List

from mic_o.core.constants import SINK_NAME, SOURCE_NAME
from mic_o.core.models import SinkInput
from mic_o.core.parsers import parse_pactl_short, parse_sink_inputs

# runner(program, args, callback(code, out, err), timeout_ms, env_extra)
Runner = Callable[..., object]
PACTL_ENV = {"LC_ALL": "C", "LANG": "C"}   # a saída do pactl é traduzida; precisamos dos rótulos em inglês


class AudioService:
    def __init__(self, runner: Runner, log: Callable[[str], None]):
        self._run = runner
        self._log = log
        self.owned_modules: List[str] = []       # módulos pactl que NÓS carregamos (e só esses descarregamos)
        self._waiters = None                     # callbacks aguardando um ensure em andamento

    def _pactl(self, args, callback, timeout_ms: int = 8000):
        self._run("pactl", args, callback, timeout_ms, PACTL_ENV)

    # ------------------------------------------------------------------
    # Microfone virtual
    # ------------------------------------------------------------------
    def probe_virtual_mic(self, cb: Callable[[bool], None]) -> None:
        """Só olha (não cria nada): cb(True) se o sink E o microfone virtual já existem."""
        def on_sinks(code, out, err):
            if code != 0 or SINK_NAME not in {n for _, n in parse_pactl_short(out)}:
                cb(False)
                return
            self._pactl(["list", "short", "sources"], on_sources)

        def on_sources(code, out, err):
            cb(code == 0 and SOURCE_NAME in {n for _, n in parse_pactl_short(out)})

        self._pactl(["list", "short", "sinks"], on_sinks)

    def ensure_virtual_mic(self, cb: Callable[[bool, bool], None]) -> None:
        """Garante que o sink + microfone virtual existem; cria o que faltar.

        cb(ok, created): `created` é True se algo foi criado agora (False = já existia e foi reaproveitado).
        Chamadas simultâneas são enfileiradas para não criar o dispositivo duas vezes.
        """
        if self._waiters is not None:
            self._waiters.append(cb)
            return
        self._waiters = [cb]
        created = []

        def finish(ok: bool):
            waiters, self._waiters = self._waiters, None
            for w in waiters:
                w(ok, bool(created))

        def on_sinks(code, out, err):
            if code != 0:
                self._log(f"pactl falhou: {err.strip()}")
                finish(False)
                return
            if SINK_NAME in {n for _, n in parse_pactl_short(out)}:
                list_sources()
                return
            self._log("Criando sink virtual…")
            self._pactl(["load-module", "module-null-sink", f"sink_name={SINK_NAME}",
                         "sink_properties=device.description=Microfone_Celular_Sink"], on_sink_loaded)

        def on_sink_loaded(code, out, err):
            if code != 0:
                self._log(f"load-module null-sink falhou: {err.strip()}")
                finish(False)
                return
            self.owned_modules.append(out.strip())
            created.append("sink")
            list_sources()

        def list_sources():
            self._pactl(["list", "short", "sources"], on_sources)

        def on_sources(code, out, err):
            if code != 0:
                self._log(f"pactl falhou: {err.strip()}")
                finish(False)
                return
            if SOURCE_NAME in {n for _, n in parse_pactl_short(out)}:
                finish(True)
                return
            self._log(f"Criando microfone virtual '{SOURCE_NAME}'…")
            self._pactl(["load-module", "module-remap-source", f"master={SINK_NAME}.monitor",
                         f"source_name={SOURCE_NAME}",
                         f"source_properties=device.description={SOURCE_NAME}"], on_source_loaded)

        def on_source_loaded(code, out, err):
            if code != 0:
                self._log(f"load-module remap-source falhou: {err.strip()}")
                finish(False)
                return
            self.owned_modules.append(out.strip())
            created.append("source")
            finish(True)

        self._pactl(["list", "short", "sinks"], on_sinks)

    def unload_owned(self, sync_runner: Callable[[str, list], object]) -> None:
        """Descarrega (de forma síncrona) só o que este app criou. Usado no encerramento."""
        for mid in reversed(self.owned_modules):
            sync_runner("pactl", ["unload-module", mid])
        self.owned_modules.clear()

    # ------------------------------------------------------------------
    # Saída de áudio padrão
    # ------------------------------------------------------------------
    def resolve_output_sink(self, cb: Callable[[str], None]) -> None:
        """Descobre a saída padrão atual (nunca o sink virtual do microfone). cb("") se não achar."""
        def pick_fallback():
            def on_sinks(code, out, err):
                names = [n for _, n in parse_pactl_short(out) if n != SINK_NAME]
                cb(names[0] if names else "")
            self._pactl(["list", "short", "sinks"], on_sinks)

        def on_default(code, out, err):
            name = out.strip()
            if code == 0 and name and name != SINK_NAME:
                cb(name)
            elif code != 0:
                self._pactl(["info"], on_info)
            else:
                pick_fallback()

        def on_info(code, out, err):
            m = re.search(r"(?m)^Default Sink:\s*(\S+)", out)
            if m and m.group(1) != SINK_NAME:
                cb(m.group(1))
            else:
                pick_fallback()

        self._pactl(["get-default-sink"], on_default)

    # ------------------------------------------------------------------
    # Roteamento do stream do scrcpy
    # ------------------------------------------------------------------
    def list_sink_inputs(self, cb: Callable[[int, List[SinkInput]], None]) -> None:
        self._pactl(["list", "sink-inputs"], lambda c, o, e: cb(c, parse_sink_inputs(o) if c == 0 else []))

    def move_sink_input(self, input_id: int, sink: str, cb: Callable[[bool, str], None]) -> None:
        self._pactl(["move-sink-input", str(input_id), sink], lambda c, o, e: cb(c == 0, e.strip()))
