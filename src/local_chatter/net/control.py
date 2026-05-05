"""TCP control channel: handshake, name exchange, heartbeats (Phase 4)."""
from __future__ import annotations

import logging
import socket
import threading
from collections.abc import Callable
from typing import Any

from local_chatter.net.protocol import decode_messages, encode_message

logger = logging.getLogger(__name__)

OnMessage = Callable[[dict[str, Any]], None]
OnClose = Callable[[str | None], None]


class ControlChannel:
    """Wraps a connected TCP socket and reads/sends JSON messages.

    Owns one recv thread; caller wires callbacks for messages and close.
    """

    def __init__(self, sock: socket.socket, on_message: OnMessage, on_close: OnClose) -> None:
        self._sock = sock
        self._on_message = on_message
        self._on_close = on_close
        self._send_lock = threading.Lock()
        self._stop = threading.Event()
        self._thread = threading.Thread(target=self._recv_loop, name="control-recv", daemon=True)

    def start(self) -> None:
        self._thread.start()

    def send(self, msg: dict[str, Any]) -> bool:
        if self._stop.is_set():
            return False
        try:
            with self._send_lock:
                self._sock.sendall(encode_message(msg))
            return True
        except OSError as e:
            logger.warning("control send failed: %s", e)
            self._fail(str(e))
            return False

    def close(self, reason: str | None = None) -> None:
        if self._stop.is_set():
            return
        self._stop.set()
        try:
            self._sock.shutdown(socket.SHUT_RDWR)
        except OSError:
            pass
        try:
            self._sock.close()
        except OSError:
            pass
        try:
            self._on_close(reason)
        except Exception:
            logger.exception("on_close handler raised")

    def _recv_loop(self) -> None:
        buffer = b""
        try:
            while not self._stop.is_set():
                try:
                    chunk = self._sock.recv(4096)
                except OSError as e:
                    self._fail(str(e))
                    return
                if not chunk:
                    self._fail("peer closed")
                    return
                buffer += chunk
                messages, buffer = decode_messages(buffer)
                for msg in messages:
                    try:
                        self._on_message(msg)
                    except Exception:
                        logger.exception("on_message handler raised")
        finally:
            if not self._stop.is_set():
                self.close("recv loop exited")

    def _fail(self, reason: str) -> None:
        if not self._stop.is_set():
            self.close(reason)


def host_accept(
    port: int,
    cancel: threading.Event | None = None,
    poll_interval: float = 0.5,
) -> socket.socket:
    """Bind, listen on `port`, accept one peer, close listener, return the peer socket.

    Polls `cancel` between accept attempts so the call can be aborted from another thread.
    """
    listener = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    listener.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    try:
        listener.bind(("0.0.0.0", port))
        listener.listen(1)
        listener.settimeout(poll_interval)
        while True:
            if cancel is not None and cancel.is_set():
                raise OSError("cancelled")
            try:
                peer_sock, peer_addr = listener.accept()
            except socket.timeout:
                continue
            logger.info("accepted peer from %s", peer_addr)
            peer_sock.settimeout(None)
            return peer_sock
    finally:
        try:
            listener.close()
        except OSError:
            pass


def client_connect(host: str, port: int, timeout: float = 5.0) -> socket.socket:
    """Open a TCP connection to (host, port). Caller wraps in ControlChannel."""
    sock = socket.create_connection((host, port), timeout=timeout)
    sock.settimeout(None)
    return sock
