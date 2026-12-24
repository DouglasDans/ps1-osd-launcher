"""Replays a psxtrace recording through the GPU and SPU models.

    python -m src.psx.replay <in.trace> <out.wav>   renders the jingle to a file

The intro itself doesn't use a file: src.psx.live_audio synthesizes while playing.
"""

import sys
import wave
from collections.abc import Callable, Iterator
from dataclasses import replace

import numpy as np

from src.psx.gpu import GPU
from src.psx.spu import CYCLES_PER_SAMPLE, SAMPLE_RATE, SPU
from src.psx.trace import CPU_HZ, Field, RegWrite, Trace


def field_rate(trace: Trace) -> float:
    """Fields per second, measured from the recorded vblank timestamps."""
    if len(trace.fields) < 2:
        return 59.94
    span = trace.fields[-1].end_cycle - trace.fields[0].end_cycle
    return (len(trace.fields) - 1) * CPU_HZ / span


# the shell gives up on a drive that doesn't answer (measured with psxtrace)
DISC_CHECK_TIMEOUT = 12.0


def disc_check_field(trace: Trace) -> int | None:
    """Index of the first field after the BIOS asks the drive for a disc: the
    boot can be held before it for as long as needed."""
    if trace.disc_check is None or len(trace.fields) < 2:
        return None
    return next((i + 1 for i, f in enumerate(trace.fields) if f.end_cycle >= trace.disc_check), None)


def with_disc_check(trace: Trace, seconds: float) -> Trace:
    """The same boot with a drive that takes `seconds` to report that there is
    no disc: nothing is drawn or keyed meanwhile (the Sony screen stays up and
    the jingle keeps ringing), and all that follows happens later."""
    seconds = min(max(seconds, 0.0), DISC_CHECK_TIMEOUT)
    at = disc_check_field(trace)
    if at is None:
        return trace
    ends = [f.end_cycle for f in trace.fields]
    period = (ends[-1] - ends[0]) / (len(ends) - 1)
    extra = round(seconds * CPU_HZ / period)
    held_from, delay = ends[at - 1], round(extra * period)
    return Trace(
        fields=trace.fields[:at]
        + [Field(held_from + round((k + 1) * period)) for k in range(extra)]
        + [Field(f.end_cycle + delay, f.gpu) for f in trace.fields[at:]],
        spu=[replace(e, cycle=e.cycle + delay) if e.cycle > held_from else e for e in trace.spu],
        disc_check=trace.disc_check,
    )


def video(trace: Trace, gpu: GPU | None = None,
          skip: Callable[[int], bool] | None = None) -> Iterator[np.ndarray]:
    """Yields the displayed RGB image (h, w, 3) at the end of every field.

    When a field repeats the commands of the two previous ones and those left
    VRAM untouched, the scene reached a fixed point (both interlace fields are
    drawn): the field is skipped and the previous image object is yielded again.

    skip(i) tells that field i won't be shown (the player is behind): a GPU
    with a `lazy` switch (HiResGPU) then only updates its VRAM, and a stale
    image is yielded. The BIOS redraws its whole scene every field, so the
    next shown field is complete again.
    """
    gpu = gpu or GPU()
    history: list[tuple[list | None, bool]] = []  # (commands, vram changed) of recent fields
    image = None
    can_skip = hasattr(gpu, "lazy")
    for i, f in enumerate(trace.fields):
        gpu.field = i & 1
        if can_skip and skip is not None and skip(i):
            gpu.lazy = True
            for port, word in f.gpu:
                if port:
                    gpu.gp1(word)
                else:
                    gpu.gp0(word)
            gpu.lazy = False
            history = history[-2:] + [(None, True)]  # not drawn: no fixed point yet
            yield image
            continue
        if len(history) >= 2 and all(cmds == f.gpu and not changed for cmds, changed in history[-2:]):
            history = history[-2:] + [(f.gpu, False)]
            yield image
            continue

        before = gpu.vram.copy()
        for port, word in f.gpu:
            if port:
                gpu.gp1(word)
            else:
                gpu.gp0(word)
        changed = not np.array_equal(before, gpu.vram)
        history = history[-2:] + [(f.gpu, changed)]
        if changed or image is None or any(port for port, _ in f.gpu):
            image = gpu.frame()
        yield image


def audio_chunks(trace: Trace, chunk: int = 4096, tail_seconds: float = 3.0,
                 spu: SPU | None = None, first: int = 0) -> Iterator[np.ndarray]:
    """Renders the jingle progressively (int16 stereo at 44.1kHz from power-on),
    applying each recorded SPU write at the sample where it happened. `first`
    skips to a later sample (writes before it are applied there)."""
    spu = spu or SPU()
    end_cycle = trace.fields[-1].end_cycle if trace.fields else 0
    total = end_cycle // CYCLES_PER_SAMPLE + int(tail_seconds * SAMPLE_RATE)
    events = trace.spu
    e = 0
    for start in range(first, total, chunk):
        stop = min(start + chunk, total)
        parts = []
        pos = start
        while e < len(events) and events[e].cycle // CYCLES_PER_SAMPLE < stop:
            ev = events[e]
            at = max(ev.cycle // CYCLES_PER_SAMPLE, pos)
            if at > pos:
                parts.append(spu.render(at - pos))
                pos = at
            if isinstance(ev, RegWrite):
                spu.write_reg(ev.reg, ev.value)
            else:
                spu.write_ram(ev.addr, ev.data)
            e += 1
        if stop > pos:
            parts.append(spu.render(stop - pos))
        yield np.concatenate(parts) if len(parts) > 1 else parts[0]


def held_audio_chunks(trace: Trace, held: Callable[[int], int | None], chunk: int = 4096,
                      tail_seconds: float = 3.0) -> Iterator[np.ndarray]:
    """audio_chunks for a drive that answers at a moment nobody knows yet.

    held(pos) is called before each chunk rendered during the wait, with the
    samples made so far; it returns None while the drive hasn't answered, then
    how many samples the wait lasted. It may block to keep the synthesis from
    running too far ahead. Being ahead when the answer comes is harmless: the
    shell takes 2.6s more to touch the sound chip."""
    at = disc_check_field(trace)
    if at is None:
        yield from audio_chunks(trace, chunk, tail_seconds)
        return
    spu = SPU()
    held_from = trace.fields[at - 1].end_cycle
    start = held_from // CYCLES_PER_SAMPLE
    before = Trace(trace.fields[:at], [e for e in trace.spu if e.cycle <= held_from])
    after = Trace(trace.fields, [e for e in trace.spu if e.cycle > held_from])
    yield from audio_chunks(before, chunk, 0, spu)
    waited = 0
    while (wait := held(start + waited)) is None:
        yield spu.render(chunk)
        waited += chunk
    while waited < wait:
        n = min(chunk, wait - waited)
        yield spu.render(n)
        waited += n
    yield from audio_chunks(after, chunk, tail_seconds, spu, first=start + waited - wait)


def audio(trace: Trace, tail_seconds: float = 3.0, spu: SPU | None = None) -> np.ndarray:
    """The whole jingle as one int16 stereo array."""
    chunks = list(audio_chunks(trace, tail_seconds=tail_seconds, spu=spu))
    return np.concatenate(chunks) if chunks else np.zeros((0, 2), dtype=np.int16)


def save_wav(trace: Trace, path: str, tail_seconds: float = 3.0) -> None:
    """Writes the jingle as a 16-bit stereo WAV, ready for pygame.mixer."""
    pcm = audio(trace, tail_seconds=tail_seconds)
    with wave.open(path, "wb") as w:
        w.setnchannels(2)
        w.setsampwidth(2)
        w.setframerate(SAMPLE_RATE)
        w.writeframes(pcm.astype("<i2").tobytes())


if __name__ == "__main__":
    from src.psx.trace import load

    if len(sys.argv) != 3:
        sys.exit("usage: python -m src.psx.replay <in.trace> <out.wav>")
    # the trace ends at the cut; its SPU tail (reverb fading after the shell
    # keys the jingle off) lasts well under a second
    save_wav(load(sys.argv[1]), sys.argv[2], tail_seconds=1.0)
