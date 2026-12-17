"""Compatibilidade: um cliente WebSocket padrão (o do Node 22, mesmo protocolo do React Native) fala com o receptor."""
import shutil
import subprocess

import pytest

from mic_o.services.receiver import PhoneReceiver

pytestmark = pytest.mark.skipif(shutil.which("node") is None, reason="node não instalado")

JS = r"""
const [port, pin] = process.argv.slice(1);
const ws = new WebSocket(`ws://127.0.0.1:${port}`);
ws.binaryType = 'arraybuffer';
const out = [];
ws.onopen = () => ws.send(JSON.stringify({type:'hello', pin, rate:16000, channels:1, name:'Node client'}));
ws.onmessage = (e) => {
  const m = JSON.parse(e.data); out.push(m);
  if (m.type === 'ok') {
    for (let i = 0; i < 5; i++) ws.send(new Uint8Array(2048).fill(i + 1).buffer);
    setTimeout(() => ws.close(), 300);
  } else { setTimeout(() => ws.close(), 100); }
};
ws.onclose = () => { console.log(JSON.stringify(out)); process.exit(0); };
ws.onerror = (e) => { console.log('ERR', e.message); process.exit(1); };
"""


def test_node_websocket_client_streams_audio_and_bad_pin_is_rejected():
    got, events = bytearray(), []

    class Sink:
        def __init__(self, rate, ch):
            pass

        def write(self, b):
            got.extend(b)

        def close(self):
            pass

    rx = PhoneReceiver("482913", port=0, host="127.0.0.1", sink_factory=Sink,
                       on_event=lambda k, d: events.append((k, d)), fail_delay=0)
    rx.start()
    try:
        def run(pin):
            return subprocess.run(["node", "-e", JS, str(rx.port), pin],
                                  capture_output=True, text=True, timeout=20).stdout
        assert '"type":"ok"' in run("482913")
        assert '"reason":"pin"' in run("000000")
    finally:
        rx.stop()
    assert len(got) == 5 * 2048 and got[0] == 1 and got[-1] == 5
    assert ("connected", "Node client") in events and ("rejected", "pin") in events
