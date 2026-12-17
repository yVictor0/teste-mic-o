"""Receptor do app do celular: recebe áudio por WebSocket (protegido por PIN) e toca no sink virtual.

Protocolo (v1):
  1. cliente abre ws://IP:PORTA
  2. cliente envia texto JSON: {"type":"hello","pin":"123456","rate":16000,"channels":1,"name":"Pixel 7"}
  3. servidor responde {"type":"ok"} ou {"type":"error","reason":"pin|locked|bad_hello|sink"} e fecha
  4. cliente envia quadros binários com PCM s16le (little-endian) no rate/channels combinados

O PCM é entregue ao `pacat`, que o toca em AndroidMic_Sink; assim aparece em Microfone_Celular.
Sem Qt: roda em uma thread própria e avisa o resto do app por `on_event(kind, detail)`.
"""
from __future__ import annotations

import asyncio
import hmac
import json
import queue
import secrets
import socket
import subprocess
import threading
import time
from typing import Callable, Dict, List, Optional

from mic_o.core.constants import SINK_NAME
from mic_o.services import ws

VALID_RATES = (8000, 16000, 22050, 24000, 32000, 44100, 48000)
MAX_FAILS = 5
LOCK_SECONDS = 30


def generate_pin() -> str:
    return f"{secrets.randbelow(10 ** 6):06d}"


def local_ip() -> str:
    """IP do PC na rede local (sem enviar nenhum pacote)."""
    s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    try:
        s.connect(("10.255.255.255", 1))
        return s.getsockname()[0]
    except OSError:
        try:
            return socket.gethostbyname(socket.gethostname())
        except OSError:
            return "127.0.0.1"
    finally:
        s.close()


class PacatSink:
    """Toca PCM no sink virtual usando `pacat` (vem com libpulse / pulseaudio-utils)."""

    def __init__(self, sink_name: str, rate: int, channels: int):
        self._proc = subprocess.Popen(
            ["pacat", "--playback", f"--device={sink_name}", "--format=s16le", f"--rate={rate}",
             f"--channels={channels}", "--client-name=mic.o", "--stream-name=Celular (app)",
             "--latency-msec=60"],
            stdin=subprocess.PIPE, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)

    def write(self, data: bytes) -> None:
        self._proc.stdin.write(data)
        self._proc.stdin.flush()

    def close(self) -> None:
        try:
            self._proc.stdin.close()
        except OSError:
            pass
        try:
            self._proc.wait(timeout=2)       # deixa o áudio em buffer terminar de tocar
        except subprocess.TimeoutExpired:
            self._proc.kill()


class _SinkWriter:
    """Escreve no sink em outra thread; se o áudio atrasar, descarta o mais antigo (mantém a latência baixa)."""

    def __init__(self, sink, max_frames: int = 40):
        self._sink = sink
        self._q: queue.Queue = queue.Queue(max_frames)
        self._t = threading.Thread(target=self._run, daemon=True)
        self._t.start()

    def put(self, data: bytes) -> None:
        try:
            self._q.put_nowait(data)
        except queue.Full:
            try:
                self._q.get_nowait()
            except queue.Empty:
                pass
            try:
                self._q.put_nowait(data)
            except queue.Full:
                pass

    def _run(self) -> None:
        while True:
            d = self._q.get()
            if d is None:
                break
            try:
                self._sink.write(d)
            except Exception:
                break
        try:
            self._sink.close()
        except Exception:
            pass

    def close(self) -> None:
        while True:
            try:
                self._q.put_nowait(None)
                break
            except queue.Full:
                try:
                    self._q.get_nowait()
                except queue.Empty:
                    pass
        self._t.join(timeout=3)


class PhoneReceiver:
    def __init__(self, pin: str, port: int = 8765, host: str = "0.0.0.0", sink_name: str = SINK_NAME,
                 sink_factory: Optional[Callable[[int, int], object]] = None,
                 on_event: Optional[Callable[[str, str], None]] = None,
                 idle_timeout: float = 15.0, fail_delay: float = 0.5):
        self.pin = pin
        self.host = host
        self.port = port
        self._sink_factory = sink_factory or (lambda rate, ch: PacatSink(sink_name, rate, ch))
        self._on_event = on_event or (lambda kind, detail: None)
        self._idle = idle_timeout
        self._fail_delay = fail_delay
        self._fails: Dict[str, List[float]] = {}     # ip -> [contagem, bloqueado_até]
        self._current = None                          # writer do cliente ativo
        self._loop: Optional[asyncio.AbstractEventLoop] = None
        self._server = None
        self._thread: Optional[threading.Thread] = None
        self._ready = threading.Event()
        self._start_error: Optional[BaseException] = None

    # ------------------------------------------------------------ ciclo de vida
    def start(self, timeout: float = 5.0) -> int:
        """Abre a porta. Levanta OSError se não der (ex.: porta em uso). Retorna a porta real."""
        self._thread = threading.Thread(target=self._run, name="mic-o-receiver", daemon=True)
        self._thread.start()
        if not self._ready.wait(timeout):
            raise OSError("tempo esgotado ao abrir o receptor")
        if self._start_error is not None:
            raise self._start_error
        self._emit("listening", str(self.port))
        return self.port

    def stop(self) -> None:
        loop = self._loop
        if loop is not None and loop.is_running():
            loop.call_soon_threadsafe(loop.stop)
        if self._thread is not None:
            self._thread.join(timeout=6)
        self._thread = None

    @property
    def running(self) -> bool:
        return self._thread is not None and self._thread.is_alive()

    def _emit(self, kind: str, detail: str = "") -> None:
        try:
            self._on_event(kind, detail)
        except Exception:
            pass

    def _run(self) -> None:
        loop = asyncio.new_event_loop()
        asyncio.set_event_loop(loop)
        self._loop = loop
        try:
            self._server = loop.run_until_complete(asyncio.start_server(self._handle, self.host, self.port))
            self.port = self._server.sockets[0].getsockname()[1]
        except OSError as e:
            self._start_error = e
            self._ready.set()
            loop.close()
            return
        self._ready.set()
        try:
            loop.run_forever()
        finally:
            self._server.close()
            tasks = asyncio.all_tasks(loop)
            for t in tasks:
                t.cancel()
            loop.run_until_complete(asyncio.gather(*tasks, return_exceptions=True))
            try:
                loop.run_until_complete(asyncio.wait_for(self._server.wait_closed(), 2))
            except Exception:
                pass
            loop.close()

    # ------------------------------------------------------------ proteção por PIN
    def _locked(self, peer: str) -> bool:
        return time.monotonic() < self._fails.get(peer, [0, 0.0])[1]

    def _fail(self, peer: str) -> None:
        rec = self._fails.setdefault(peer, [0, 0.0])
        rec[0] += 1
        if rec[0] >= MAX_FAILS:
            rec[0] = 0
            rec[1] = time.monotonic() + LOCK_SECONDS

    async def _reject(self, writer, reason: str) -> None:
        self._emit("rejected", reason)
        try:
            writer.write(ws.encode_frame(ws.OP_TEXT, json.dumps({"type": "error", "reason": reason}).encode()))
            writer.write(ws.encode_frame(ws.OP_CLOSE, b"\x03\xe8"))
            await writer.drain()
        except (ConnectionError, OSError):
            pass

    # ------------------------------------------------------------ conexão
    async def _handle(self, reader, writer) -> None:
        peer = (writer.get_extra_info("peername") or ("?",))[0]
        wr: Optional[_SinkWriter] = None
        accepted = False
        try:
            try:
                upgraded = await asyncio.wait_for(ws.server_handshake(reader, writer), 5)
            except (asyncio.TimeoutError, ws.WSError, asyncio.IncompleteReadError,
                    asyncio.LimitOverrunError, ConnectionError, UnicodeError):
                return
            if not upgraded:
                return
            if self._locked(peer):
                await self._reject(writer, "locked")
                return
            try:
                op, data = await asyncio.wait_for(ws.read_message(reader, max_size=4096), 5)
                hello = json.loads(data)
                if op != ws.OP_TEXT or not isinstance(hello, dict) or hello.get("type") != "hello":
                    raise ValueError
            except (asyncio.TimeoutError, ws.WSError, asyncio.IncompleteReadError, ConnectionError, ValueError):
                await self._reject(writer, "bad_hello")
                return
            if not hmac.compare_digest(str(hello.get("pin", "")).encode(), str(self.pin).encode()):
                self._fail(peer)
                await asyncio.sleep(self._fail_delay)
                await self._reject(writer, "pin")
                return
            self._fails.pop(peer, None)
            rate, channels = hello.get("rate", 16000), hello.get("channels", 1)
            if rate not in VALID_RATES or channels not in (1, 2):
                await self._reject(writer, "bad_hello")
                return
            name = str(hello.get("name") or "celular")[:40]

            old, self._current = self._current, None
            if old is not None:                         # um celular novo substitui o anterior
                old.close()
            try:
                sink = self._sink_factory(rate, channels)
            except Exception:
                await self._reject(writer, "sink")
                return
            wr = _SinkWriter(sink)
            self._current = writer
            writer.write(ws.encode_frame(ws.OP_TEXT, json.dumps({"type": "ok"}).encode()))
            await writer.drain()
            accepted = True
            self._emit("connected", name)

            while True:
                op, data = await asyncio.wait_for(ws.read_message(reader), self._idle)
                if op == ws.OP_BIN:
                    wr.put(data)
                elif op == ws.OP_PING:
                    writer.write(ws.encode_frame(ws.OP_PONG, data))
                    await writer.drain()
                elif op == ws.OP_CLOSE:
                    writer.write(ws.encode_frame(ws.OP_CLOSE, data[:2]))
                    await writer.drain()
                    break
        except (asyncio.TimeoutError, asyncio.IncompleteReadError, ConnectionError, ws.WSError, OSError):
            pass
        finally:
            if wr is not None:
                wr.close()
            if accepted and self._current is writer:     # se foi substituído, quem substituiu já avisou
                self._current = None
                self._emit("disconnected", "")
            try:
                writer.close()
            except Exception:
                pass
