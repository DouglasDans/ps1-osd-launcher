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
# how far ahead of the playback to synthesize while the drive hasn't answered;
# the shell only touches the sound chip 2.6s after the answer
_HELD_LEAD = int(1.5 * SAMPLE_RATE)
_UNKNOWN = -1


def _synthesize(trace_path: str, tail_seconds: float, buffer, done, played, wait, finished) -> None:
    from src.psx.replay import held_audio_chunks
    from src.psx.trace import load

    out = np.frombuffer(buffer, dtype=np.int16).reshape(-1, 2)

    def held(pos: int) -> int | None:
        while wait.value == _UNKNOWN and pos - played.value > _HELD_LEAD:
            time.sleep(0.01)
        return None if wait.value == _UNKNOWN else wait.value

    pos = 0
    for pcm in held_audio_chunks(load(trace_path), held, _CHUNK, tail_seconds):
        pcm = pcm[:len(out) - pos]
        out[pos:pos + len(pcm)] = pcm
        pos += len(pcm)
        done.value = pos  # published only after the samples are in place
        if pos == len(out):
            break
    finished.value = 1


class LiveAudio:
    """The sound of the trace in trace_path. The jingle rings on while the BIOS
    waits for the disc, until release() tells how long the wait was;
    max_wait (seconds) only sizes the buffer."""

    def __init__(self, trace_path: str, trace, max_wait: float = 60.0, tail_seconds: float = 1.0) -> None:
        ctx = multiprocessing.get_context("spawn")
        end = trace.fields[-1].end_cycle if trace.fields else 0
        size = end // CYCLES_PER_SAMPLE + int((max_wait + tail_seconds) * SAMPLE_RATE)
        self._buffer = ctx.RawArray("h", size * 2)
        self._samples = memoryview(self._buffer).cast("B")
        self._done = ctx.Value("q", 0, lock=False)
        self._played = ctx.Value("q", 0, lock=False)
        self._wait = ctx.Value("q", _UNKNOWN, lock=False)
        self._finished = ctx.Value("b", 0, lock=False)
        self.underruns = 0
        self._device = None
        self._process = ctx.Process(target=_synthesize, daemon=True,
                                    args=(trace_path, tail_seconds, self._buffer, self._done,
                                          self._played, self._wait, self._finished))
        self._process.start()

    def release(self, seconds: float) -> None:
        """The drive answered, `seconds` after it was asked."""
        self._wait.value = round(seconds * SAMPLE_RATE)

    @property
    def synthesized(self) -> int:
        return self._done.value

    def wait_ready(self, seconds_ahead: float = 1.0, timeout: float = 5.0) -> bool:
        """Waits for a head start, so playback never catches up with the synthesizer."""
        goal = int(seconds_ahead * SAMPLE_RATE)
        end = time.perf_counter() + timeout
        while self._done.value < goal and not self._finished.value and time.perf_counter() < end:
            if not self._process.is_alive():
                break
            time.sleep(0.005)
        return self._done.value >= goal or bool(self._finished.value)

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
        finished = self._finished.value  # read first: it is set after the last samples
        pos = self._played.value
        n = max(min(wanted, self._done.value - pos), 0)
        out[:n * 4] = self._samples[pos * 4:(pos + n) * 4]
        if n < wanted:
            out[n * 4:] = bytes((wanted - n) * 4)
            if not finished:
                self.underruns += 1
        self._played.value = pos + n

    @property
    def playing(self) -> bool:
        return self._device is not None and not (self._finished.value and self._played.value >= self._done.value)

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
