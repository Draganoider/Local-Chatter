"""Microphone capture: sd.InputStream → send queue.

Phase 1: every frame is pushed (no VAD). Phase 2 will add VAD with
hangover/pre-roll so silence is not transmitted.
"""
from __future__ import annotations

import logging
import queue
import threading
import time
from collections.abc import Callable

import numpy as np
import sounddevice as sd

from local_chatter.net.protocol import (
    BYTES_PER_FRAME,
    FRAME_SAMPLES,
    SAMPLE_RATE,
)

logger = logging.getLogger(__name__)

# (seq, ts_ms, pcm_bytes)
Frame = tuple[int, int, bytes]


class AudioCapture:
    def __init__(
        self,
        send_queue: queue.Queue[Frame],
        device: int | None = None,
        on_error: Callable[[str], None] | None = None,
    ) -> None:
        self._send_queue = send_queue
        self._device = device
        self._on_error = on_error
        self._stream: sd.InputStream | None = None
        self._seq = 0
        self._t0_ms = 0
        self._dropped = 0
        self._seq_lock = threading.Lock()

    def start(self) -> None:
        if self._stream is not None:
            return
        self._t0_ms = int(time.monotonic() * 1000)
        try:
            self._stream = sd.InputStream(
                samplerate=SAMPLE_RATE,
                channels=1,
                dtype="int16",
                blocksize=FRAME_SAMPLES,
                device=self._device,
                callback=self._callback,
            )
            self._stream.start()
            logger.info("audio capture started (device=%s)", self._device)
        except sd.PortAudioError as e:
            logger.error("could not start input stream: %s", e)
            self._stream = None
            if self._on_error:
                self._on_error(str(e))

    def stop(self) -> None:
        s = self._stream
        self._stream = None
        if s is not None:
            try:
                s.stop()
                s.close()
            except sd.PortAudioError:
                pass
        if self._dropped:
            logger.info("capture dropped %d frame(s) (queue full)", self._dropped)

    def _callback(self, indata, frames, _time_info, status) -> None:
        if status:
            logger.debug("input status: %s", status)
        if frames != FRAME_SAMPLES:
            return
        with self._seq_lock:
            seq = self._seq & 0xFFFF
            self._seq += 1
        ts_ms = (int(time.monotonic() * 1000) - self._t0_ms) & 0xFFFFFFFF
        if indata.dtype != np.int16:
            pcm = indata.astype(np.int16).tobytes()
        else:
            pcm = bytes(indata)
        if len(pcm) != BYTES_PER_FRAME:
            return
        try:
            self._send_queue.put_nowait((seq, ts_ms, pcm))
        except queue.Full:
            self._dropped += 1
