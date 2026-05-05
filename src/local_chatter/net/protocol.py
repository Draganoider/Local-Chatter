"""Wire protocol constants and message helpers.

Control plane: line-delimited JSON over TCP.
Audio plane (Phase 1+): UDP with a 6-byte header (uint16 seq, uint32 ts_ms)
followed by 16-bit mono PCM @ 16 kHz, 20 ms frames (640 bytes per frame).
"""
from __future__ import annotations

import json
import struct
from typing import Any

PROTOCOL_VERSION = 1
DEFAULT_PORT = 50_777

SAMPLE_RATE = 16_000
FRAME_MS = 20
FRAME_SAMPLES = SAMPLE_RATE * FRAME_MS // 1000  # 320
BYTES_PER_FRAME = FRAME_SAMPLES * 2             # int16
AUDIO_HEADER = struct.Struct("!HI")             # seq (uint16), ts_ms (uint32)


def hello_message(name: str) -> dict[str, Any]:
    return {"type": "hello", "name": name, "version": PROTOCOL_VERSION}


def audio_ready_message(udp_port: int) -> dict[str, Any]:
    return {"type": "audio_ready", "udp_port": int(udp_port)}


def bye_message() -> dict[str, Any]:
    return {"type": "bye"}


def encode_message(msg: dict[str, Any]) -> bytes:
    return (json.dumps(msg, separators=(",", ":")) + "\n").encode("utf-8")


def decode_messages(buffer: bytes) -> tuple[list[dict[str, Any]], bytes]:
    """Split a buffer on newlines into JSON messages; return (messages, remainder)."""
    messages: list[dict[str, Any]] = []
    while True:
        nl = buffer.find(b"\n")
        if nl < 0:
            return messages, buffer
        line, buffer = buffer[:nl], buffer[nl + 1 :]
        if not line.strip():
            continue
        try:
            messages.append(json.loads(line.decode("utf-8")))
        except (UnicodeDecodeError, json.JSONDecodeError):
            continue
