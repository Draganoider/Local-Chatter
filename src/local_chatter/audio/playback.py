"""Speaker playback: sd.OutputStream pulls from a deque.

Phase 1: naive deque (overflow drops oldest, underflow → silence).
Phase 2: replaced/extended by a seq-aware jitter buffer with drift mitigation.
"""
from __future__ import annotations

import collections
import logging
import threading
from collections.abc import Callable

import numpy as np
import sounddevice as sd

from local_chatter.net.protocol import BYTES_PER_FRAME, FRAME_SAMPLES, SAMPLE_RATE

logger = logging.getLogger(__name__)

SILENCE = bytes(BYTES_PER_FRAME)


class AudioPlayback:
    def __init__(
        self,
        device: int | None = None,
        max_queue_frames: int = 20,
        on_error: Callable[[str], None] | None = None,
    ) -> None:
        self._device = device
        self._on_error = on_error
        self._deque: collections.deque[bytes] = collections.deque(maxlen=max_queue_frames)
        self._lock = threading.Lock()
        self._gain = 1.0
        self._muted = False
        self._stream: sd.OutputStream | None = None
        self._underruns = 0

    def set_gain(self, gain: float) -> None:
        with self._lock:
            self._gain = max(0.0, min(2.0, float(gain)))

    def set_muted(self, muted: bool) -> None:
        with self._lock:
            self._muted = bool(muted)

    def push(self, pcm: bytes) -> None:
        if len(pcm) != BYTES_PER_FRAME:
            return
        with self._lock:
            self._deque.append(pcm)

    def start(self) -> None:
        if self._stream is not None:
            return
        try:
            self._stream = sd.OutputStream(
                samplerate=SAMPLE_RATE,
                channels=1,
                dtype="int16",
                blocksize=FRAME_SAMPLES,
                device=self._device,
                callback=self._callback,
            )
            self._stream.start()
            logger.info("audio playback started (device=%s)", self._device)
        except sd.PortAudioError as e:
            logger.error("could not start output stream: %s", e)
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
        if self._underruns:
            logger.info("playback had %d underrun(s)", self._underruns)

    def _callback(self, outdata, frames, _time_info, status) -> None:
        if status:
            logger.debug("output status: %s", status)
        if frames != FRAME_SAMPLES:
            outdata.fill(0)
            return
        with self._lock:
            try:
                pcm = self._deque.popleft()
                got_audio = True
            except IndexError:
                pcm = SILENCE
                self._underruns += 1
                got_audio = False
            gain = 0.0 if self._muted else self._gain

        if not got_audio or gain == 0.0:
            outdata.fill(0)
            return
        samples = np.frombuffer(pcm, dtype=np.int16)
        if gain == 1.0:
            outdata[:] = samples.reshape(-1, 1)
        else:
            scaled = samples.astype(np.float32) * gain
            np.clip(scaled, -32768, 32767, out=scaled)
            outdata[:] = scaled.astype(np.int16).reshape(-1, 1)
