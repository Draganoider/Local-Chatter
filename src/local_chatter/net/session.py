"""Top-level call session state machine.

Phase 0: TCP control channel only.
Phase 1: adds UDP audio transport and one-way audio (host mic → client speakers).
Phase 2+: bidirectional, VAD, jitter buffer.
"""
from __future__ import annotations

import logging
import socket
import threading
from dataclasses import dataclass
from enum import Enum
from typing import Any

from local_chatter.audio.capture import AudioCapture
from local_chatter.audio.playback import AudioPlayback
from local_chatter.net import control
from local_chatter.net.control import ControlChannel
from local_chatter.net.protocol import (
    audio_ready_message,
    bye_message,
    hello_message,
)
from local_chatter.net.transport import AudioTransport

logger = logging.getLogger(__name__)


class State(str, Enum):
    IDLE = "idle"
    CONNECTING = "connecting"
    CONNECTED = "connected"
    DISCONNECTING = "disconnecting"
    ERROR = "error"


class Role(str, Enum):
    HOST = "host"
    CLIENT = "client"


@dataclass(frozen=True)
class Snapshot:
    state: State
    peer_name: str = ""
    info: str = ""
    error: str = ""


class Session:
    """Owns control + audio for a single 1:1 call.

    Thread-safe: mutators acquire `_lock`. The GUI polls `snapshot()` from
    the Tk after-loop, so callbacks don't need to marshal across threads.
    """

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._state: State = State.IDLE
        self._info = "Ready"
        self._peer_name = ""
        self._error = ""
        self._username = ""

        self._role: Role | None = None
        self._peer_ip = ""
        self._control: ControlChannel | None = None
        self._transport: AudioTransport | None = None
        self._capture: AudioCapture | None = None
        self._playback: AudioPlayback | None = None

        self._cancel = threading.Event()

        # Phase 3 will wire these from config
        self._input_device: int | None = None
        self._output_device: int | None = None

    # ---- public API ----

    def snapshot(self) -> Snapshot:
        with self._lock:
            return Snapshot(
                state=self._state,
                peer_name=self._peer_name,
                info=self._info,
                error=self._error,
            )

    def set_input_device(self, device: int | None) -> None:
        with self._lock:
            self._input_device = device

    def set_output_device(self, device: int | None) -> None:
        with self._lock:
            self._output_device = device

    def start_host(self, port: int, username: str) -> None:
        with self._lock:
            if self._state is not State.IDLE:
                return
            self._state = State.CONNECTING
            self._info = f"Listening on port {port}…"
            self._peer_name = ""
            self._error = ""
            self._username = username
            self._role = Role.HOST
            self._peer_ip = ""
            self._cancel.clear()
        threading.Thread(
            target=self._run_host, args=(port,), name="session-host", daemon=True
        ).start()

    def start_client(self, host_ip: str, port: int, username: str) -> None:
        with self._lock:
            if self._state is not State.IDLE:
                return
            self._state = State.CONNECTING
            self._info = f"Connecting to {host_ip}:{port}…"
            self._peer_name = ""
            self._error = ""
            self._username = username
            self._role = Role.CLIENT
            self._peer_ip = host_ip
            self._cancel.clear()
        threading.Thread(
            target=self._run_client, args=(host_ip, port),
            name="session-client", daemon=True,
        ).start()

    def disconnect(self) -> None:
        with self._lock:
            if self._state in (State.IDLE, State.DISCONNECTING):
                return
            self._state = State.DISCONNECTING
            self._info = "Disconnecting…"
            ctrl = self._control
        self._cancel.set()
        self._teardown_audio()
        if ctrl is not None:
            ctrl.send(bye_message())
            ctrl.close("local disconnect")
        else:
            self._goto_idle("Disconnected")

    # ---- internal: connect flow ----

    def _run_host(self, port: int) -> None:
        try:
            sock = control.host_accept(port, cancel=self._cancel)
        except OSError as e:
            if self._cancel.is_set():
                self._goto_idle("Cancelled")
            else:
                self._goto_error(f"Could not host on port {port}: {e}")
            return
        self._wire_control(sock)

    def _run_client(self, host_ip: str, port: int) -> None:
        try:
            sock = control.client_connect(host_ip, port)
        except OSError as e:
            self._goto_error(f"Could not connect to {host_ip}:{port}: {e}")
            return
        self._wire_control(sock)

    def _wire_control(self, sock: socket.socket) -> None:
        try:
            peer_ip = sock.getpeername()[0]
        except OSError:
            peer_ip = ""
        ctrl = ControlChannel(sock, on_message=self._on_message, on_close=self._on_close)
        with self._lock:
            self._control = ctrl
            if peer_ip:
                self._peer_ip = peer_ip
            username = self._username
        ctrl.start()
        ctrl.send(hello_message(username))

    # ---- internal: message handlers ----

    def _on_message(self, msg: dict[str, Any]) -> None:
        kind = msg.get("type")
        if kind == "hello":
            self._handle_hello(msg)
        elif kind == "audio_ready":
            self._handle_audio_ready(msg)
        elif kind == "bye":
            with self._lock:
                ctrl = self._control
            if ctrl is not None:
                ctrl.close("peer said bye")
        elif kind == "ping":
            with self._lock:
                ctrl = self._control
            if ctrl is not None:
                ctrl.send({"type": "pong"})
        elif kind == "pong":
            pass
        else:
            logger.debug("ignoring unknown message: %s", msg)

    def _handle_hello(self, msg: dict[str, Any]) -> None:
        peer_name = str(msg.get("name") or "peer")
        with self._lock:
            self._peer_name = peer_name
            self._state = State.CONNECTED
            self._info = f"Connected to {peer_name}"
            self._error = ""
            role = self._role
            ctrl = self._control

        # Set up our audio side and announce our UDP port to the peer.
        # Phase 1 is one-way: host captures, client plays.
        transport: AudioTransport
        capture: AudioCapture | None = None
        playback: AudioPlayback | None = None

        if role is Role.CLIENT:
            playback = AudioPlayback(
                device=self._output_device,
                on_error=self._on_audio_error,
            )
            transport = AudioTransport(on_frame=lambda _s, _t, pcm: playback.push(pcm))
        else:
            transport = AudioTransport(on_frame=None)
            capture = AudioCapture(
                send_queue=transport.send_queue,
                device=self._input_device,
                on_error=self._on_audio_error,
            )

        with self._lock:
            self._transport = transport
            self._capture = capture
            self._playback = playback

        if ctrl is not None:
            ctrl.send(audio_ready_message(transport.local_port))

    def _handle_audio_ready(self, msg: dict[str, Any]) -> None:
        peer_udp_port = int(msg.get("udp_port") or 0)
        if not (1 <= peer_udp_port <= 65535):
            logger.warning("peer sent invalid udp_port: %r", msg.get("udp_port"))
            return

        with self._lock:
            transport = self._transport
            capture = self._capture
            playback = self._playback
            peer_ip = self._peer_ip

        if transport is None or not peer_ip:
            return
        transport.set_peer(peer_ip, peer_udp_port)
        if playback is not None:
            playback.start()
        transport.start()
        if capture is not None:
            capture.start()
        logger.info("audio active (peer %s:%d)", peer_ip, peer_udp_port)

    def _on_audio_error(self, message: str) -> None:
        logger.error("audio error: %s", message)
        with self._lock:
            if self._state is State.CONNECTED:
                self._info = f"Audio error: {message}"

    # ---- internal: teardown ----

    def _teardown_audio(self) -> None:
        with self._lock:
            capture = self._capture
            playback = self._playback
            transport = self._transport
            self._capture = None
            self._playback = None
            self._transport = None
        if capture is not None:
            capture.stop()
        if transport is not None:
            transport.stop()
        if playback is not None:
            playback.stop()

    def _on_close(self, reason: str | None) -> None:
        with self._lock:
            was = self._state
        self._teardown_audio()
        if was is State.DISCONNECTING:
            self._goto_idle("Disconnected")
        else:
            self._goto_error(f"Connection lost: {reason or 'unknown'}")

    def _goto_idle(self, info: str) -> None:
        with self._lock:
            self._state = State.IDLE
            self._info = info
            self._peer_name = ""
            self._error = ""
            self._control = None
            self._role = None
            self._peer_ip = ""

    def _goto_error(self, message: str) -> None:
        with self._lock:
            self._state = State.ERROR
            self._info = message
            self._error = message
            self._peer_name = ""
            self._control = None
            self._role = None
            self._peer_ip = ""
