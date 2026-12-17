"""Receptor do app: testado de ponta a ponta com um cliente WebSocket de verdade (loopback) e um sink falso."""
import asyncio
import json
import time

import pytest

from mic_o.services import ws
from mic_o.services.receiver import PhoneReceiver, generate_pin

PIN = "482913"


class FakeSink:
    def __init__(self, rate, channels):
        self.rate, self.channels = rate, channels
        self.data = bytearray()
        self.closed = False

    def write(self, b):
        self.data += b

    def close(self):
        self.closed = True


@pytest.fixture
def rx():
    sinks, events = [], []

    def factory(rate, ch):
        s = FakeSink(rate, ch)
        sinks.append(s)
        return s

    r = PhoneReceiver(PIN, port=0, host="127.0.0.1", sink_factory=factory,
                      on_event=lambda k, d: events.append((k, d)), fail_delay=0, idle_timeout=2)
    r.start()
    r.sinks, r.events = sinks, events
    yield r
    r.stop()


def wait_for(cond, timeout=3.0):
    end = time.time() + timeout
    while time.time() < end:
        if cond():
            return True
        time.sleep(0.02)
    return cond()


def send(rx, pin=PIN, pcm=b"", rate=16000, channels=1, name="Pixel", chunk=2048):
    return asyncio.run(ws.stream_pcm("127.0.0.1", rx.port, pin, pcm, rate, channels, chunk, False, name))


def test_good_client_audio_reaches_sink_and_events_fire(rx):
    pcm = bytes(range(256)) * 40                      # 10 KB de "áudio"
    reply = send(rx, pcm=pcm, name="Pixel 7")
    assert reply == {"type": "ok"}
    assert wait_for(lambda: rx.sinks and rx.sinks[0].closed)
    assert bytes(rx.sinks[0].data) == pcm
    assert (rx.sinks[0].rate, rx.sinks[0].channels) == (16000, 1)
    kinds = [k for k, _ in rx.events]
    assert kinds[:2] == ["listening", "connected"] and ("connected", "Pixel 7") in rx.events
    assert wait_for(lambda: ("disconnected", "") in rx.events)


def test_wrong_pin_is_rejected_and_never_opens_sink(rx):
    reply = send(rx, pin="000000", pcm=b"\x01\x02" * 100)
    assert reply == {"type": "error", "reason": "pin"}
    time.sleep(0.2)
    assert rx.sinks == [] and ("rejected", "pin") in rx.events


def test_lockout_after_repeated_failures_even_with_right_pin(rx):
    for _ in range(5):
        assert send(rx, pin="111111")["reason"] == "pin"
    assert send(rx, pin=PIN) == {"type": "error", "reason": "locked"}


def test_invalid_rate_rejected(rx):
    assert send(rx, rate=12345)["reason"] == "bad_hello"


def test_stereo_48k_is_passed_to_sink(rx):
    assert send(rx, rate=48000, channels=2, pcm=b"\x00\x01" * 64)["type"] == "ok"
    assert wait_for(lambda: rx.sinks)
    assert (rx.sinks[0].rate, rx.sinks[0].channels) == (48000, 2)


def test_plain_http_gets_a_friendly_page(rx):
    async def get():
        r, w = await asyncio.open_connection("127.0.0.1", rx.port)
        w.write(b"GET / HTTP/1.1\r\nHost: x\r\n\r\n")
        await w.drain()
        data = await r.read(1000)
        w.close()
        return data
    data = asyncio.run(get())
    assert b"200 OK" in data and b"mic.o" in data


def test_garbage_does_not_crash_server(rx):
    async def junk():
        r, w = await asyncio.open_connection("127.0.0.1", rx.port)
        w.write(b"\x00\xff\x13 not a websocket \r\n\r\n")
        await w.drain()
        w.close()
    asyncio.run(junk())
    assert send(rx, pcm=b"\x00\x00" * 10)["type"] == "ok"     # continua atendendo


def test_second_phone_replaces_first_without_wrong_disconnect_event(rx):
    async def scenario():
        r1, w1 = await asyncio.open_connection("127.0.0.1", rx.port)
        await ws.client_handshake(r1, w1, "127.0.0.1", rx.port)
        hello = lambda n: ws.encode_frame(ws.OP_TEXT, json.dumps(
            {"type": "hello", "pin": PIN, "rate": 16000, "channels": 1, "name": n}).encode(), mask=True)
        w1.write(hello("A"))
        await w1.drain()
        await ws.read_message(r1, require_mask=False)
        reply2 = await ws.stream_pcm("127.0.0.1", rx.port, PIN, b"\x01\x00" * 50, realtime=False, name="B")
        await asyncio.sleep(0.3)
        w1.close()
        return reply2
    assert asyncio.run(scenario())["type"] == "ok"
    names = [d for k, d in rx.events if k == "connected"]
    assert names == ["A", "B"]


def test_idle_client_is_dropped(rx):
    async def idle():
        r, w = await asyncio.open_connection("127.0.0.1", rx.port)
        await ws.client_handshake(r, w, "127.0.0.1", rx.port)
        w.write(ws.encode_frame(ws.OP_TEXT, json.dumps(
            {"type": "hello", "pin": PIN, "rate": 16000, "channels": 1, "name": "idle"}).encode(), mask=True))
        await w.drain()
        await ws.read_message(r, require_mask=False)
        await asyncio.sleep(2.6)                        # > idle_timeout (2 s) sem mandar nada
        w.close()
    asyncio.run(idle())
    assert ("disconnected", "") in rx.events


def test_port_in_use_raises_oserror():
    a = PhoneReceiver(PIN, port=0, host="127.0.0.1")
    a.start()
    try:
        b = PhoneReceiver(PIN, port=a.port, host="127.0.0.1")
        with pytest.raises(OSError):
            b.start()
    finally:
        a.stop()


def test_stop_is_clean_with_connected_client():
    r = PhoneReceiver(PIN, port=0, host="127.0.0.1", sink_factory=FakeSink, fail_delay=0)
    r.start()

    async def hold():
        rd, wr = await asyncio.open_connection("127.0.0.1", r.port)
        await ws.client_handshake(rd, wr, "127.0.0.1", r.port)
        wr.write(ws.encode_frame(ws.OP_TEXT, json.dumps(
            {"type": "hello", "pin": PIN, "rate": 16000, "channels": 1, "name": "x"}).encode(), mask=True))
        await wr.drain()
        await ws.read_message(rd, require_mask=False)
        t0 = time.time()
        await asyncio.get_running_loop().run_in_executor(None, r.stop)
        wr.close()
        return time.time() - t0
    assert asyncio.run(hold()) < 5
    assert not r.running


def test_pin_generator_format():
    pins = {generate_pin() for _ in range(50)}
    assert all(len(p) == 6 and p.isdigit() for p in pins) and len(pins) > 25


def test_ws_frame_roundtrip_sizes():
    async def go():
        for size in (0, 5, 125, 126, 70000):
            payload = bytes(i % 251 for i in range(size))
            reader = asyncio.StreamReader()
            reader.feed_data(ws.encode_frame(ws.OP_BIN, payload, mask=True))
            reader.feed_eof()
            assert await ws.read_message(reader) == (ws.OP_BIN, payload)
    asyncio.run(go())


def test_fragmented_message_and_unmasked_rejected():
    async def go():
        reader = asyncio.StreamReader()
        reader.feed_data(ws.encode_frame(ws.OP_TEXT, b"ab", mask=True, fin=False)
                         + ws.encode_frame(ws.OP_CONT, b"cd", mask=True, fin=True))
        assert await ws.read_message(reader) == (ws.OP_TEXT, b"abcd")
        reader = asyncio.StreamReader()
        reader.feed_data(ws.encode_frame(ws.OP_BIN, b"x", mask=False))
        with pytest.raises(ws.WSError):
            await ws.read_message(reader)
    asyncio.run(go())
