"""Controlador: orquestra os services e expõe signals Qt para a UI (sem widgets)."""
from __future__ import annotations

import shutil
import time
from collections import deque
from typing import Optional

from PySide6.QtCore import QObject, QProcess, QProcessEnvironment, QTimer, Signal

from mic_o.core.config import ConfigStore
from mic_o.core.constants import (APP_PORT_DEFAULT, AUDIO_FAIL_RE, CONSENT_KEY, RECEIVER_KEY, MODE_LABEL, MODE_MIC, MODE_OFF, MODE_PLAYBACK,
                                  REQUIRED_TOOLS, SINK_NAME, SOURCE_NAME, STATE_HINT, VALID_COMMANDS)
from mic_o.infra.process import run_cmd, run_sync
from mic_o.services import scrcpy as scrcpy_svc
from mic_o.services.adb import AdbService
from mic_o.services.audio import AudioService
from mic_o.services.receiver import PhoneReceiver, generate_pin, local_ip


class Controller(QObject):
    log = Signal(str)
    mode_changed = Signal(str)
    busy_changed = Signal(bool)
    devices_changed = Signal(list, str)
    missing_deps = Signal(list)
    pair_succeeded = Signal(str)
    show_requested = Signal()
    virtual_mic_changed = Signal(bool)     # True = microfone virtual pronto para uso
    consent_needed = Signal()              # a UI deve pedir permissão para criar o microfone virtual
    receiver_changed = Signal(str, str)    # (estado: off|waiting|connected|error, detalhe) do receptor do app
    _rx_event = Signal(str, str)           # interno: eventos vindos da thread do receptor

    def __init__(self, store: Optional[ConfigStore] = None):
        super().__init__()
        self.store = store or ConfigStore()
        self.store.migrate_legacy()
        self.cfg = self.store.load()
        self.audio = AudioService(run_cmd, self._log)
        self.adb = AdbService(run_cmd, self._log)

        self.devices: list = []
        self.selected: str = self.cfg.get("last_device", "") or ""
        self.mode = MODE_OFF
        self.busy = False
        self.virtual_mic_ready = False
        self.scrcpy: Optional[QProcess] = None

        self._gen = 0                      # invalida cadeias assíncronas canceladas
        self._source = "mic"
        self._pending_mode = MODE_MIC
        self._target_sink = ""
        self._intentional = False
        self._after_stop = None
        self._fallback_pending = False
        self._fallback_done = False
        self._started_at = 0.0
        self._tail: deque = deque(maxlen=12)
        self._has_no_window = False
        self._refreshing = False
        self._devices_ready = False
        self._pending_cmd: Optional[str] = None
        self._mode_after_consent: Optional[str] = None
        self.receiver: Optional[PhoneReceiver] = None
        self.rx_state, self.rx_detail = "off", ""
        self._start_rx_after_mic = False
        self._rx_event.connect(self._on_rx_event)

        self._poll = QTimer(self)
        self._poll.setInterval(600)
        self._poll.timeout.connect(self._poll_tick)
        self._poll_busy = False
        self._poll_ticks = 0
        self._poll_extra = -1
        self._moved: set = set()

        self._refresh_timer = QTimer(self)
        self._refresh_timer.setInterval(4000)
        self._refresh_timer.timeout.connect(self.refresh_devices)

    # ------------------------------------------------------------ utilidades
    def _log(self, msg: str):
        print(msg, flush=True)
        self.log.emit(msg)

    def _set_busy(self, busy: bool):
        if busy != self.busy:
            self.busy = busy
            self.busy_changed.emit(busy)

    def _set_mode(self, mode: str):
        self.mode = mode
        self.mode_changed.emit(mode)

    # --------------------------------------------------------------- startup
    def startup(self):
        missing = [t for t in REQUIRED_TOOLS if shutil.which(t) is None]
        self.missing_deps.emit(missing)
        if missing:
            self._log("Dependências ausentes: " + ", ".join(missing) + " (veja a aba Ajuda).")

        # Ao abrir: só olha se o microfone virtual já existe (não cria nada sem permissão).
        if "pactl" not in missing:
            self.audio.probe_virtual_mic(self._on_probe)
        else:
            self.virtual_mic_changed.emit(False)

        if "scrcpy" not in missing:
            run_cmd("scrcpy", ["--version"], self._on_version, 5000)
            run_cmd("scrcpy", ["--help"], self._on_help, 8000)
        if "adb" not in missing:
            self.refresh_devices()
            self._refresh_timer.start()
        else:
            self._devices_ready = True
            self._flush_pending()

    # ------------------------------------------------- microfone virtual
    @property
    def consent(self) -> Optional[bool]:
        return self.cfg.get(CONSENT_KEY)

    def _on_probe(self, exists: bool):
        if exists:
            self.virtual_mic_ready = True
            self._log(f"Microfone virtual '{SOURCE_NAME}' já existe — reaproveitando.")
            self.virtual_mic_changed.emit(True)
            self._maybe_start_receiver(True)
        elif self.consent is True:
            self.check_virtual_mic()                 # já permitiu antes: cria direto
        elif self.consent is None:
            self.virtual_mic_changed.emit(False)     # 1ª abertura: pede permissão
            self._ask_consent()
        else:
            self._log("Microfone virtual desativado (você recusou a criação). "
                      "Use o botão 'Criar microfone virtual' quando quiser.")
            self.virtual_mic_changed.emit(False)

    def _ask_consent(self):
        self._log("Aguardando sua permissão para criar o microfone virtual…")
        self.consent_needed.emit()

    def request_virtual_mic(self):
        """Botão 'Criar microfone virtual': cria se já há permissão, senão pergunta."""
        if self.consent is True:
            self.check_virtual_mic()
        else:
            self._ask_consent()

    def set_consent(self, allowed: bool):
        """Resposta da UI ao pedido de permissão."""
        self.cfg[CONSENT_KEY] = bool(allowed)
        self.store.save(self.cfg)
        pending, self._mode_after_consent = self._mode_after_consent, None
        if not allowed:
            self._log("Ok, o microfone virtual não será criado.")
            self.virtual_mic_changed.emit(False)
            self._set_busy(False)
            if self._start_rx_after_mic:
                self._start_rx_after_mic = False
                self._set_rx("off", "")
            return
        self._log("Permissão concedida.")
        self.check_virtual_mic(then_mode=pending)

    def check_virtual_mic(self, then_mode: Optional[str] = None):
        self._log("Verificando microfone virtual…")
        self.audio.ensure_virtual_mic(lambda ok, created: self._on_virtual_mic(ok, created, then_mode))

    def _on_virtual_mic(self, ok: bool, created: bool, then_mode: Optional[str] = None):
        self.virtual_mic_ready = ok
        if ok:
            if created:
                self._log(f"Microfone virtual '{SOURCE_NAME}' criado.")
            else:
                self._log(f"Microfone virtual '{SOURCE_NAME}' já existe — reaproveitando.")
        else:
            self._log("Erro: não foi possível preparar o microfone virtual (pactl). "
                      "PulseAudio/PipeWire-pulse está rodando?")
        self.virtual_mic_changed.emit(ok)
        if ok and then_mode:
            self.request_mode(then_mode)             # o usuário tinha pedido o modo antes da permissão
        self._maybe_start_receiver(ok)

    def _on_version(self, code, out, err):
        text = (out + err).strip()
        first = text.splitlines()[0] if text else "versão desconhecida"
        self._log(f"Detectado: {first}")
        ver = scrcpy_svc.parse_version(text)
        if ver and ver[0] < 2:
            self._log("AVISO: scrcpy < 2.0 não suporta áudio. Atualize (veja a aba Ajuda).")

    def _on_help(self, code, out, err):
        self._has_no_window = "--no-window" in (out + err)

    # --------------------------------------------------------------- devices
    def refresh_devices(self):
        if self._refreshing:
            return
        self._refreshing = True
        self.adb.list_devices(self._on_devices)

    def _on_devices(self, code, devs, err):
        self._refreshing = False
        if code == 0:
            self._apply_devices(devs)
        elif not self._devices_ready:
            self._log(f"adb falhou: {err.strip() or code}")
        if not self._devices_ready:
            self._devices_ready = True
            self._flush_pending()

    def _apply_devices(self, devs: list):
        old_sel, old_devs = self.selected, self.devices
        serials = [d.serial for d in devs]
        if self.selected not in serials:
            pref = self.cfg.get("last_device")
            if pref in serials:
                self.selected = pref
            elif devs:
                ready = [d for d in devs if d.state == "device"]
                self.selected = (ready or devs)[0].serial
            else:
                self.selected = ""
        self.devices = devs
        if devs != old_devs or self.selected != old_sel:
            if devs != old_devs:
                self._log(f"Celulares detectados: {len(devs)}")
            self.devices_changed.emit(devs, self.selected)

    def select_serial(self, serial: str):
        self.selected = serial
        if serial:
            self.cfg["last_device"] = serial
            self.store.save(self.cfg)

    def _selected_device(self):
        return next((d for d in self.devices if d.serial == self.selected), None)

    # ------------------------------------------------------------- Wi-Fi ADB
    def pair(self, addr: str, code: str):
        def done(ok, ip):
            if ok:
                self.cfg["last_ip"] = ip
                self.store.save(self.cfg)
                self.pair_succeeded.emit(ip)
        self.adb.pair(addr, code, done)

    def connect_wifi(self, addr: str):
        def done(ok, norm):
            if ok:
                self.cfg["last_connect"] = norm
                self.cfg["last_ip"] = norm.rsplit(":", 1)[0]
                self.cfg["last_device"] = norm
                self.store.save(self.cfg)
                self.selected = norm
                self.refresh_devices()
        self.adb.connect(addr, done)

    def disconnect_wifi(self, addr: str):
        self.adb.disconnect(addr, self.refresh_devices)

    # ---------------------------------------------------------- comandos CLI
    def handle_command(self, cmd: str):
        if cmd not in VALID_COMMANDS:
            return
        if cmd == "show":
            self.show_requested.emit()
            return
        if cmd == "ping":
            return
        if cmd != "stop" and not self._devices_ready:
            self._pending_cmd = cmd
            return
        self._execute(cmd)

    def _flush_pending(self):
        if self._pending_cmd:
            cmd, self._pending_cmd = self._pending_cmd, None
            self._execute(cmd)

    def _execute(self, cmd: str):
        if cmd == "toggle":
            self.toggle()
        elif cmd == "mic":
            self.request_mode(MODE_MIC)
        elif cmd == "playback":
            self.request_mode(MODE_PLAYBACK)
        elif cmd == "stop":
            self.stop()

    # -------------------------------------------------------------- modos
    def toggle(self):
        self.request_mode(MODE_PLAYBACK if self.mode == MODE_MIC else MODE_MIC)

    def _precheck(self) -> str:
        missing = [t for t in REQUIRED_TOOLS if shutil.which(t) is None]
        if missing:
            return "Faltam programas: " + ", ".join(missing) + " (aba Ajuda)."
        dev = self._selected_device()
        if not dev:
            return "Nenhum celular selecionado. Conecte por USB ou use a aba Conexão Wi-Fi."
        if dev.state != "device":
            return f"Celular '{dev.serial}' está '{dev.state}'. " + STATE_HINT.get(dev.state, "")
        return ""

    def request_mode(self, mode: str):
        if mode == MODE_OFF:
            self.stop()
            return
        if self.busy:
            self._log("Aguarde, operação em andamento…")
            return
        if self.mode == mode and self.scrcpy is not None:
            self._log(f"{MODE_LABEL[mode]} já está ativo.")
            return
        err = self._precheck()
        if err:
            self._log(err)
            return
        self._gen += 1
        gen = self._gen
        self._set_busy(True)
        self._log(f"Ativando: {MODE_LABEL[mode]}…")
        self._stop_scrcpy(lambda: self._prepare_audio(mode, gen))

    def stop(self):
        self._gen += 1                      # cancela qualquer ativação em andamento
        if self.scrcpy is None:
            self._set_busy(False)
            self._set_mode(MODE_OFF)
            self._log("Desligado.")
            return
        self._log("Desligando scrcpy…")
        self._stop_scrcpy(None)

    def _stop_scrcpy(self, then):
        proc = self.scrcpy
        if proc is None:
            if then:
                then()
            return
        self._intentional = True
        self._after_stop = then
        proc.terminate()

        def force():
            try:
                if proc.state() != QProcess.ProcessState.NotRunning:
                    proc.kill()
            except RuntimeError:
                pass
        QTimer.singleShot(2500, force)

    # ------------------------------------------------------- áudio (pactl)
    def _prepare_audio(self, mode: str, gen: int):
        if gen != self._gen:
            return
        if mode == MODE_MIC:
            if self.consent is True:
                # Revalida o mic virtual a cada ativação (barato; cobre o caso de ele ter sido removido).
                self.audio.ensure_virtual_mic(lambda ok, created: self._after_mic_ready(ok, created, gen))
            else:
                # Sem permissão: só usa se já existir; senão, pergunta.
                self.audio.probe_virtual_mic(lambda exists: self._mic_without_consent(exists, gen))
        else:
            self.audio.resolve_output_sink(lambda sink: self._launch(MODE_PLAYBACK, sink, gen))

    def _mic_without_consent(self, exists: bool, gen: int):
        if gen != self._gen:
            return
        if exists:
            self._after_mic_ready(True, False, gen)
            return
        self._set_busy(False)
        self._mode_after_consent = MODE_MIC
        self._ask_consent()

    def _after_mic_ready(self, ok: bool, created: bool, gen: int):
        self.virtual_mic_ready = ok
        self.virtual_mic_changed.emit(ok)
        if gen != self._gen:
            return
        if not ok:
            self._log("Erro: não foi possível criar o microfone virtual (pactl).")
            self._set_busy(False)
            return
        if created:
            self._log(f"Microfone virtual '{SOURCE_NAME}' recriado.")
        self._launch(MODE_MIC, SINK_NAME, gen)

    # ---------------------------------------------------------------- scrcpy
    def _launch(self, mode: str, sink: str, gen: int, source: Optional[str] = None):
        if gen != self._gen:
            return
        if not sink:
            self._log("Aviso: nenhuma saída de áudio encontrada; usando roteamento padrão.")
        source = source or scrcpy_svc.source_for_mode(mode)
        args = scrcpy_svc.build_args(self.selected, source, self._has_no_window)

        proc = QProcess(self)
        proc.setProcessChannelMode(QProcess.ProcessChannelMode.MergedChannels)
        env = QProcessEnvironment.systemEnvironment()
        if sink:
            # Força o destino do stream (evita que o gerenciador de sessão "lembre"
            # o destino do modo anterior); o move-sink-input é a garantia extra.
            env.insert("PULSE_SINK", sink)
        proc.setProcessEnvironment(env)
        proc.readyReadStandardOutput.connect(self._on_scrcpy_output)
        proc.started.connect(self._on_scrcpy_started)
        proc.finished.connect(self._on_scrcpy_finished)
        proc.errorOccurred.connect(self._on_scrcpy_error)

        self.scrcpy = proc
        self._source = source
        self._pending_mode = mode
        self._target_sink = sink
        self._fallback_pending = False
        self._started_at = time.monotonic()
        self._tail.clear()
        self._log("Executando: scrcpy " + " ".join(args) + (f"  (áudio -> {sink})" if sink else ""))
        proc.start("scrcpy", args)

    def _on_scrcpy_started(self):
        self._set_mode(self._pending_mode)
        self._set_busy(False)
        self.store.write_state(self.scrcpy.processId() if self.scrcpy else 0, self.mode, self.selected)
        self._poll_busy = False
        self._poll_ticks = 0
        self._poll_extra = -1
        self._moved = set()
        self._poll.start()

    def _on_scrcpy_output(self):
        proc = self.scrcpy
        if proc is None:
            return
        data = bytes(proc.readAllStandardOutput()).decode(errors="replace")
        for line in data.splitlines():
            line = line.strip()
            if not line:
                continue
            self._tail.append(line)
            self._log("scrcpy: " + line)
            if (self._source == "playback" and not self._fallback_pending
                    and not self._fallback_done and AUDIO_FAIL_RE.search(line)):
                self._fallback_pending = True
                self._log("'playback' não suportado neste aparelho; tentando 'output'…")
                proc.terminate()

    def _on_scrcpy_error(self, error):
        if error == QProcess.ProcessError.FailedToStart:
            self._log("Erro: não foi possível iniciar o scrcpy.")
            proc, self.scrcpy = self.scrcpy, None
            if proc:
                proc.deleteLater()
            self._poll.stop()
            self._set_mode(MODE_OFF)
            self._set_busy(False)

    def _on_scrcpy_finished(self, code, status):
        proc, self.scrcpy = self.scrcpy, None
        self._poll.stop()
        self.store.remove_state()
        runtime = time.monotonic() - self._started_at
        if proc is not None:
            for line in bytes(proc.readAllStandardOutput()).decode(errors="replace").splitlines():
                if line.strip():
                    self._tail.append(line.strip())
                    self._log("scrcpy: " + line.strip())
            proc.deleteLater()

        intentional, self._intentional = self._intentional, False
        if intentional:
            self._log("scrcpy encerrado.")
            self._set_mode(MODE_OFF)
            cb, self._after_stop = self._after_stop, None
            if cb:
                cb()
            else:
                self._set_busy(False)
            return

        if (self._source == "playback" and not self._fallback_done
                and (self._fallback_pending or runtime < 8)):
            self._fallback_done = True
            self._log("Fallback automático: --audio-source=output")
            self._launch(self._pending_mode, self._target_sink, self._gen, source="output")
            return

        self._set_mode(MODE_OFF)
        self._set_busy(False)
        tail = " | ".join(list(self._tail)[-3:])
        self._log(f"scrcpy terminou (código {code}). {tail}")

    # ------------------- mover o stream do scrcpy para o sink correto (poll)
    def _poll_tick(self):
        if self.scrcpy is None:
            self._poll.stop()
            return
        self._poll_ticks += 1
        if self._poll_ticks > 40:
            self._poll.stop()
            if not self._moved:
                self._log("Não localizei o stream do scrcpy no servidor de áudio "
                          "(ok se o PULSE_SINK já direcionou corretamente).")
            return
        if self._poll_busy:
            return
        self._poll_busy = True
        self.audio.list_sink_inputs(self._on_sink_inputs)

    def _on_sink_inputs(self, code, inputs):
        self._poll_busy = False
        if code != 0 or self.scrcpy is None or not self._target_sink:
            return
        pid = self.scrcpy.processId()
        sink = self._target_sink
        for si in inputs:
            if si.id in self._moved:
                continue
            ours = (si.pid == pid) if si.pid is not None else \
                ("scrcpy" in (si.name + si.binary).lower())
            if not ours:
                continue
            self._moved.add(si.id)
            self.audio.move_sink_input(
                si.id, sink,
                lambda ok, err: self._log(f"Áudio do celular roteado para '{sink}'." if ok
                                          else f"move-sink-input falhou: {err}"))
        if self._moved:
            self._poll_extra = 3 if self._poll_extra < 0 else self._poll_extra - 1
            if self._poll_extra <= 0:
                self._poll.stop()

    # ------------------------------------------------- receptor do app
    @property
    def app_pin(self) -> str:
        pin = self.cfg.get("app_pin")
        if not (isinstance(pin, str) and len(pin) == 6 and pin.isdigit()):
            pin = generate_pin()
            self.cfg["app_pin"] = pin
            self.store.save(self.cfg)
        return pin

    @property
    def app_port(self) -> int:
        port = self.cfg.get("app_port", APP_PORT_DEFAULT)
        return port if isinstance(port, int) and 1024 <= port <= 65535 else APP_PORT_DEFAULT

    def app_info(self) -> dict:
        port = self.receiver.port if self.receiver else self.app_port
        return {"ip": local_ip(), "port": port, "pin": self.app_pin}

    def _set_rx(self, state: str, detail: str = ""):
        self.rx_state, self.rx_detail = state, detail
        self.receiver_changed.emit(state, detail)

    def start_receiver(self):
        """Liga o receptor do app (cria/usa o microfone virtual antes, se precisar)."""
        if self.receiver is not None:
            return
        self.cfg[RECEIVER_KEY] = True
        self.store.save(self.cfg)
        if self.virtual_mic_ready:
            self._do_start_receiver()
        else:
            self._start_rx_after_mic = True
            self.request_virtual_mic()

    def stop_receiver(self):
        self.cfg[RECEIVER_KEY] = False
        self.store.save(self.cfg)
        self._start_rx_after_mic = False
        self._halt_receiver()
        self._set_rx("off", "")
        self._log("Receptor do app desligado.")

    def _halt_receiver(self):
        rx, self.receiver = self.receiver, None
        if rx is not None:
            rx.stop()

    def _maybe_start_receiver(self, mic_ok: bool):
        wanted = self._start_rx_after_mic or bool(self.cfg.get(RECEIVER_KEY))
        self._start_rx_after_mic = False
        if not wanted or self.receiver is not None:
            return
        if mic_ok:
            self._do_start_receiver()
        else:
            self._set_rx("error", "microfone virtual indisponível")

    def _do_start_receiver(self):
        rx = PhoneReceiver(self.app_pin, self.app_port,
                           on_event=lambda kind, detail: self._rx_event.emit(kind, detail))
        try:
            rx.start()
        except OSError as e:
            self._log(f"Receptor do app: não foi possível abrir a porta {self.app_port}: {e}")
            self._set_rx("error", f"porta {self.app_port} em uso ou bloqueada")
            return
        self.receiver = rx
        info = self.app_info()
        self._log(f"Receptor do app ligado em {info['ip']}:{info['port']} (PIN {info['pin']}).")
        self._set_rx("waiting", "")

    def regenerate_pin(self):
        self.cfg["app_pin"] = generate_pin()
        self.store.save(self.cfg)
        if self.receiver is not None:
            self.receiver.pin = self.cfg["app_pin"]
        self._log("Novo PIN gerado. Atualize o PIN no app do celular.")
        self.receiver_changed.emit(self.rx_state, self.rx_detail)

    def _on_rx_event(self, kind: str, detail: str):
        if self.receiver is None:
            return
        if kind == "connected":
            self._log(f"App conectado: {detail}.")
            self._set_rx("connected", detail)
        elif kind == "disconnected":
            self._log("App desconectou.")
            self._set_rx("waiting", "")
        elif kind == "rejected":
            hint = {"pin": "PIN incorreto", "locked": "muitas tentativas (bloqueado por 30 s)",
                    "bad_hello": "mensagem inválida", "sink": "sem saída de áudio virtual"}.get(detail, detail)
            self._log(f"Receptor do app: conexão recusada ({hint}).")

    # -------------------------------------------------------------- shutdown
    def shutdown(self):
        self._refresh_timer.stop()
        self._poll.stop()
        self._halt_receiver()
        proc = self.scrcpy
        if proc is not None and proc.state() != QProcess.ProcessState.NotRunning:
            self._intentional = True
            proc.terminate()
            if not proc.waitForFinished(2000):
                proc.kill()
                proc.waitForFinished(1000)
        self.store.remove_state()
        self.audio.unload_owned(run_sync)    # só descarrega o que nós criamos
