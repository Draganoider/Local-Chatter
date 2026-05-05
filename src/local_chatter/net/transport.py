"""UDP audio transport: sender + receiver threads on a shared socket."""
from __future__ import annotations

import logging
import queue
import socket
import threading
from collections.abc import Callable

from local_chatter.net.protocol import AUDIO_HEADER, BYTES_PER_FRAME

logger = logging.getLogger(__name__)

# (seq, ts_ms, pcm_bytes)
OutgoingFrame = tuple[int, int, bytes]
OnAudioFrame = Callable[[int, int, bytes], None]  # seq, ts_ms, pcm


class AudioTransport:
    """One UDP socket, ephemeral local port, sends to a peer addr.

    Peer addr is set after the audio_ready handshake completes.
    """

    def __init__(self, on_frame: OnAudioFrame | None = None) -> None:
        self._sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        self._sock.bind(("0.0.0.0", 0))
        self._sock.settimeout(0.5)
        self._local_port = self._sock.getsockname()[1]
        self._on_frame = on_frame
        self._peer_addr: tuple[str, int] | None = None
        self._send_queue: queue.Queue[OutgoingFrame] = queue.Queue(maxsize=20)
        self._stop = threading.Event()
        self._send_thread = threading.Thread(
            target=self._send_loop, name="udp-send", daemon=True
        )
        self._recv_thread = threading.Thread(
            target=self._recv_loop, name="udp-recv", daemon=True
        )

    @property
    def local_port(self) -> int:
        return self._local_port

    @property
    def send_queue(self) -> queue.Queue[OutgoingFrame]:
        return self._send_queue

    def set_peer(self, host: str, port: int) -> None:
        self._peer_addr = (host, port)
        logger.info("audio peer set to %s:%d", host, port)

    def start(self) -> None:
        if self._on_frame is not None:
            self._recv_thread.start()
        self._send_thread.start()

    def stop(self) -> None:
        if self._stop.is_set():
            return
        self._stop.set()
        try:
            self._sock.close()
        except OSError:
            pass

    def _send_loop(self) -> None:
        while not self._stop.is_set():
            try:
                seq, ts_ms, pcm = self._send_queue.get(timeout=0.25)
            except queue.Empty:
                continue
            peer = self._peer_addr
            if peer is None:
                continue
            packet = AUDIO_HEADER.pack(seq & 0xFFFF, ts_ms & 0xFFFFFFFF) + pcm
            try:
                self._sock.sendto(packet, peer)
            except OSError as e:
                if not self._stop.is_set():
                    logger.warning("udp send failed: %s", e)

    def _recv_loop(self) -> None:
        assert self._on_frame is not None
        while not self._stop.is_set():
            try:
                data, _addr = self._sock.recvfrom(2048)
            except socket.timeout:
                continue
            except OSError:
                if self._stop.is_set():
                    return
                continue
            if len(data) != AUDIO_HEADER.size + BYTES_PER_FRAME:
                continue
            seq, ts_ms = AUDIO_HEADER.unpack_from(data, 0)
            pcm = data[AUDIO_HEADER.size:]
            try:
                self._on_frame(seq, ts_ms, pcm)
            except Exception:
                logger.exception("on_frame handler raised")
