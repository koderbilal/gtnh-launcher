"""Player count of a Minecraft server via the Server List Ping protocol (no extra dependencies)."""

from __future__ import annotations

import json
import socket
import struct
import time
from dataclasses import dataclass
from typing import Optional


@dataclass
class ServerStatus:
    online: int
    maximum: int
    version: str = ""
    motd: str = ""
    latency_ms: int = 0


def _varint(value: int) -> bytes:
    value &= 0xFFFFFFFF
    out = bytearray()
    while True:
        byte = value & 0x7F
        value >>= 7
        out.append(byte | (0x80 if value else 0))
        if not value:
            return bytes(out)


def _read_varint(sock: socket.socket) -> int:
    result = 0
    for shift in range(0, 35, 7):
        chunk = sock.recv(1)
        if not chunk:
            raise ConnectionError("connection closed")
        result |= (chunk[0] & 0x7F) << shift
        if not chunk[0] & 0x80:
            return result
    raise ValueError("varint too long")


def _read_exact(sock: socket.socket, n: int) -> bytes:
    data = bytearray()
    while len(data) < n:
        chunk = sock.recv(min(65536, n - len(data)))
        if not chunk:
            raise ConnectionError("connection closed")
        data += chunk
    return bytes(data)


def _motd(description) -> str:
    if isinstance(description, str):
        return description
    if isinstance(description, dict):
        text = str(description.get("text", ""))
        return text + "".join(_motd(e) for e in description.get("extra", []))
    return ""


def ping(host: str, port: int = 25565, timeout: float = 4.0) -> Optional[ServerStatus]:
    """Ask a server for its status; None when it can't be reached or answers nonsense."""
    try:
        started = time.monotonic()
        with socket.create_connection((host, port), timeout=timeout) as sock:
            sock.settimeout(timeout)
            host_bytes = host.encode("utf-8")
            handshake = b"\x00" + _varint(-1) + _varint(len(host_bytes)) + host_bytes + struct.pack(">H", port) + _varint(1)
            sock.sendall(_varint(len(handshake)) + handshake + b"\x01\x00")
            length = _read_varint(sock)
            if not 0 < length < 1 << 22:
                return None
            payload = _read_exact(sock, length)
        latency = int((time.monotonic() - started) * 1000)
        packet_id, offset = _parse_varint(payload, 0)
        if packet_id != 0:
            return None
        text_len, offset = _parse_varint(payload, offset)
        data = json.loads(payload[offset : offset + text_len].decode("utf-8", errors="replace"))
        players = data.get("players") or {}
        return ServerStatus(
            online=int(players.get("online", 0)),
            maximum=int(players.get("max", 0)),
            version=str((data.get("version") or {}).get("name", "")),
            motd=_motd(data.get("description")),
            latency_ms=latency,
        )
    except (OSError, ValueError, KeyError, TypeError, ConnectionError):
        return None


def _parse_varint(data: bytes, offset: int) -> tuple[int, int]:
    result = 0
    for shift in range(0, 35, 7):
        byte = data[offset]
        offset += 1
        result |= (byte & 0x7F) << shift
        if not byte & 0x80:
            return result, offset
    raise ValueError("varint too long")
