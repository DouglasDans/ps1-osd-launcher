"""Plays a trace's sound while it is being synthesized.

The SPU model runs in its own process, ahead of what is playing, so neither
the drawing nor the interpreter lock can starve it; the audio device pulls
finished samples straight from shared memory. If the synthesizer ever falls
behind, the device plays silence and resumes where it stopped.
"""

import logging
import multiprocessing
import time

import numpy as np
import pygame
from pygame._sdl2 import audio as sdl2_audio
from pygame._sdl2 import sdl2

from src.psx.spu import CYCLES_PER_SAMPLE, SAMPLE_RATE

log = logging.getLogger("ps1.psx.audio")

_CHUNK = 4410  # samples synthesized at a time
_DEVICE_CHUNK = 1024  # samples the device asks for at a time (23ms)


def total_samples(trace, tail_seconds: float) -> int:
    end = trace.fields[-1].end_cycle if trace.fields else 0
    return end // CYCLES_PER_SAMPLE + int(tail_seconds * SAMPLE_RATE)


def _synthesize(trace_path: str, disc_check: float, tail_seconds: float, buffer, done) -> None:
    from src.psx.replay import audio_chunks, with_disc_check
    from src.psx.trace import load

    out = np.frombuffer(buffer, dtype=np.int16).reshape(-1, 2)
    pos = 0
    for pcm in audio_chunks(with_disc_check(load(trace_path), disc_check), _CHUNK, tail_seconds):
        out[pos:pos + len(pcm)] = pcm
        pos += len(pcm)
        done.value = pos  # published only after the samples are in place


class LiveAudio:
    """`trace` is the one in trace_path, already stretched by disc_check."""

    def __init__(self, trace_path: str, trace, disc_check: float = 0.0, tail_seconds: float = 1.0) -> None:
        ctx = multiprocessing.get_context("spawn")
        self.total = total_samples(trace, tail_seconds)
        self._buffer = ctx.RawArray("h", self.total * 2)
        self._samples = memoryview(self._buffer).cast("B")
        self._done = ctx.Value("q", 0, lock=False)
        self._pos = 0
        self.underruns = 0
        self._device = None
        self._process = ctx.Process(target=_synthesize, daemon=True,
                                    args=(trace_path, disc_check, tail_seconds, self._buffer, self._done))
        self._process.start()

    @property
    def synthesized(self) -> int:
        return self._done.value

    def wait_ready(self, seconds_ahead: float = 1.0, timeout: float = 5.0) -> bool:
        """Waits for a head start, so playback never catches up with the synthesizer."""
        goal = min(int(seconds_ahead * SAMPLE_RATE), self.total)
        end = time.perf_counter() + timeout
        while self._done.value < goal and time.perf_counter() < end:
            if not self._process.is_alive() and self._done.value < goal:
                break
            time.sleep(0.005)
        return self._done.value >= goal

    def start(self) -> bool:
        try:
            if not pygame.mixer.get_init():
                sdl2.init_subsystem(sdl2.INIT_AUDIO)
            self._device = sdl2_audio.AudioDevice(
                devicename=None, iscapture=False, frequency=SAMPLE_RATE, audioformat=sdl2_audio.AUDIO_S16,
                numchannels=2, chunksize=_DEVICE_CHUNK, allowed_changes=0, callback=self._fill)
            self._device.pause(0)
        except (pygame.error, AttributeError):
            log.exception("Áudio indisponível — intro sem som")
            self._device = None
            return False
        return True

    def _fill(self, _device, out) -> None:
        wanted = len(out) // 4
        n = max(min(wanted, self._done.value - self._pos), 0)
        a = self._pos * 4
        out[:n * 4] = self._samples[a:a + n * 4]
        if n < wanted:
            out[n * 4:] = bytes((wanted - n) * 4)
            if self._pos + n < self.total:
                self.underruns += 1
        self._pos += n

    @property
    def playing(self) -> bool:
        return self._device is not None and self._pos < self.total

    def stop(self) -> None:
        """Silences it and frees the audio device for the apps."""
        if self._device is not None:
            self._device.close()
            self._device = None
        if self._process.is_alive():
            self._process.terminate()
        self._process.join(timeout=1)
        if self.underruns:
            log.warning("Síntese de áudio atrasou %d vezes", self.underruns)
