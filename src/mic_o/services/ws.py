"""WebSocket mínimo (RFC 6455) só com a biblioteca padrão — sem dependências extras.

Suporta o que o app precisa: handshake, quadros texto/binário/ping/pong/close e fragmentação.
Também traz um cliente de teste (`stream_pcm`) usado no autoteste e nos testes automatizados.
"""
from __future__ import annotations

import asyncio
import base64
import hashlib
import json
import os
import struct
from typing import Optional, Tuple

GUID = b"258EAFA5-E914-47DA-95CA-C5AB0DC85B11"
OP_CONT, OP_TEXT, OP_BIN, OP_CLOSE, OP_PING, OP_PONG = 0, 1, 2, 8, 9, 10

PLAIN_HTTP_REPLY = (
    "mic.o: receptor ativo. Abra o app mic.o no celular para conectar."
)


class WSError(Exception):
    pass


def accept_key(key: str) -> str:
    return base64.b64encode(hashlib.sha1(key.encode() + GUID).digest()).decode()


def _xor_mask(data: bytes, key: bytes) -> bytes:
    n = len(data)
    if not n:
        return b""
    k = (key * (n // 4 + 1))[:n]
    return (int.from_bytes(data, "big") ^ int.from_bytes(k, "big")).to_bytes(n, "big")


def encode_frame(opcode: int, payload: bytes = b"", mask: bool = False, fin: bool = True) -> bytes:
    b0 = (0x80 if fin else 0) | opcode
    n = len(payload)
    mbit = 0x80 if mask else 0
    if n < 126:
        head = struct.pack("!BB", b0, mbit | n)
    elif n < 65536:
        head = struct.pack("!BBH", b0, mbit | 126, n)
    else:
        head = struct.pack("!BBQ", b0, mbit | 127, n)
    if mask:
        key = os.urandom(4)
        return head + key + _xor_mask(payload, key)
    return head + payload


async def read_message(reader: asyncio.StreamReader, max_size: int = 1 << 20,
                       require_mask: bool = True) -> Tuple[int, bytes]:
    """Lê uma mensagem completa. Retorna (opcode, payload). Quadros de controle voltam como estão."""
    opcode: Optional[int] = None
    chunks: list = []
    total = 0
    while True:
        b0, b1 = await reader.readexactly(2)
        fin = bool(b0 & 0x80)
        op = b0 & 0x0F
        masked = bool(b1 & 0x80)
        n = b1 & 0x7F
        if require_mask and not masked:
            raise WSError("cliente não mascarou o quadro")
        if n == 126:
            n = struct.unpack("!H", await reader.readexactly(2))[0]
        elif n == 127:
            n = struct.unpack("!Q", await reader.readexactly(8))[0]
        if n > max_size:
            raise WSError("quadro grande demais")
        key = await reader.readexactly(4) if masked else None
        data = await reader.readexactly(n) if n else b""
        if key:
            data = _xor_mask(data, key)
        if op >= 8:
            if not fin or n > 125:
                raise WSError("quadro de controle inválido")
            return op, data
        if op != OP_CONT:
            opcode, chunks, total = op, [data], n
        else:
            if opcode is None:
                raise WSError("continuação inesperada")
            chunks.append(data)
            total += n
            if total > max_size:
                raise WSError("mensagem grande demais")
        if fin:
            return opcode, b"".join(chunks)


async def server_handshake(reader: asyncio.StreamReader, writer: asyncio.StreamWriter) -> bool:
    """True se virou WebSocket. Para um GET comum (ex.: navegador), responde uma página de texto e devolve False."""
    head = await reader.readuntil(b"\r\n\r\n")
    lines = head.decode("latin-1").split("\r\n")
    if not lines[0].startswith("GET "):
        raise WSError("método inválido")
    headers = {}
    for line in lines[1:]:
        if ":" in line:
            k, v = line.split(":", 1)
            headers[k.strip().lower()] = v.strip()
    if headers.get("upgrade", "").lower() != "websocket" or "sec-websocket-key" not in headers:
        body = PLAIN_HTTP_REPLY.encode()
        writer.write(b"HTTP/1.1 200 OK\r\nContent-Type: text/plain; charset=utf-8\r\n"
                     b"Connection: close\r\nContent-Length: " + str(len(body)).encode() + b"\r\n\r\n" + body)
        await writer.drain()
        return False
    writer.write(("HTTP/1.1 101 Switching Protocols\r\nUpgrade: websocket\r\nConnection: Upgrade\r\n"
                  f"Sec-WebSocket-Accept: {accept_key(headers['sec-websocket-key'])}\r\n\r\n").encode())
    await writer.drain()
    return True


async def client_handshake(reader: asyncio.StreamReader, writer: asyncio.StreamWriter,
                           host: str, port: int) -> None:
    key = base64.b64encode(os.urandom(16)).decode()
    writer.write((f"GET / HTTP/1.1\r\nHost: {host}:{port}\r\nUpgrade: websocket\r\n"
                  f"Connection: Upgrade\r\nSec-WebSocket-Key: {key}\r\nSec-WebSocket-Version: 13\r\n\r\n").encode())
    await writer.drain()
    resp = (await reader.readuntil(b"\r\n\r\n")).decode("latin-1")
    if " 101 " not in resp.split("\r\n")[0] or accept_key(key).lower() not in resp.lower():
        raise WSError("handshake recusado")


async def stream_pcm(host: str, port: int, pin: str, pcm: bytes, rate: int = 16000, channels: int = 1,
                     chunk: int = 2048, realtime: bool = True, name: str = "teste") -> dict:
    """Cliente de teste: conecta, autentica e envia PCM s16le. Retorna a resposta do servidor ({"type": "ok"|"error"})."""
    reader, writer = await asyncio.open_connection(host, port)
    try:
        await client_handshake(reader, writer, host, port)
        hello = {"type": "hello", "pin": pin, "rate": rate, "channels": channels, "name": name}
        writer.write(encode_frame(OP_TEXT, json.dumps(hello).encode(), mask=True))
        await writer.drain()
        op, data = await read_message(reader, require_mask=False)
        reply = json.loads(data) if op == OP_TEXT else {"type": "error", "reason": "resposta inválida"}
        if reply.get("type") != "ok":
            return reply
        per_sec = rate * 2 * channels
        for i in range(0, len(pcm), chunk):
            part = pcm[i:i + chunk]
            writer.write(encode_frame(OP_BIN, part, mask=True))
            await writer.drain()
            if realtime:
                await asyncio.sleep(len(part) / per_sec)
        writer.write(encode_frame(OP_CLOSE, b"", mask=True))
        await writer.drain()
        return reply
    finally:
        writer.close()
