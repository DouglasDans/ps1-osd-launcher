import struct
import time

import numpy as np
import pygame
import pytest

from src.psx.live_audio import LiveAudio
from src.psx.replay import audio, with_disc_check
from src.psx.spu import SAMPLE_RATE
from src.psx.trace import CPU_HZ, MAGIC, load

FIELD = 565_000


@pytest.fixture
def tone(tmp_path):
    """A trace that keys a loud voice on right away."""
    block = bytes([0x00, 0x03]) + bytes([0x44] * 14)
    out = bytearray(MAGIC)
    out += b"R" + struct.pack("<QII", 0, 0x1000, len(block)) + block
    for reg, value in ((0x1AA, 0xC000), (0x180, 0x3FFF), (0x182, 0x3FFF), (0x000, 0x3FFF), (0x002, 0x3FFF),
                       (0x004, 0x1000), (0x006, 0x200), (0x008, 0x000F), (0x00A, 0), (0x188, 1)):
        out += b"S" + struct.pack("<QHH", 0, reg, value)
    out += b"D" + struct.pack("<Q", FIELD)
    for i in range(6):
        out += b"V" + struct.pack("<Q", FIELD * (i + 1))
    path = tmp_path / "tone.trace"
    path.write_bytes(bytes(out))
    return str(path)


def _pull(player, samples: int) -> np.ndarray:
    out = bytearray(b"\x55" * samples * 4)
    player._fill(None, memoryview(out))
    return np.frombuffer(bytes(out), dtype=np.int16).reshape(-1, 2)


def test_plays_what_the_spu_model_renders(tone):
    trace = with_disc_check(load(tone), 0.5)
    waited = (trace.fields[-1].end_cycle - load(tone).fields[-1].end_cycle) / CPU_HZ
    player = LiveAudio(tone, load(tone), tail_seconds=0.1)
    try:
        player.release(waited)
        assert player.wait_ready(seconds_ahead=60, timeout=20)
        got = np.concatenate([_pull(player, 1000) for _ in range(player.synthesized // 1000 + 1)])
    finally:
        player.stop()

    expected = audio(trace, tail_seconds=0.1)
    assert np.abs(expected).max() > 1000
    assert np.array_equal(got[:len(expected)], expected)
    assert len(got) - len(expected) < 1001 and not got[len(expected) + 1:].any()
    assert player.underruns == 0


def test_silence_without_skipping_when_the_synthesizer_is_behind(tone):
    player = LiveAudio(tone, load(tone), tail_seconds=0.1)
    try:
        player.release(0)
        assert player.wait_ready(seconds_ahead=60, timeout=20)
        ready = player.synthesized
        player._done.value, player._finished.value = 100, 0
        late = _pull(player, 1000)
        player._done.value = ready
        rest = _pull(player, 1000)
    finally:
        player.stop()

    expected = audio(load(tone), tail_seconds=0.1)
    assert np.array_equal(late[:100], expected[:100]) and not late[100:].any()
    assert np.array_equal(rest, expected[100:1100])
    assert player.underruns == 1


def test_keeps_ringing_just_ahead_of_the_playback_until_the_drive_answers(tone):
    player = LiveAudio(tone, load(tone), tail_seconds=0.1)
    try:
        assert player.wait_ready(seconds_ahead=1.5, timeout=20)
        time.sleep(0.3)
        assert player.synthesized < 2 * SAMPLE_RATE  # doesn't run away
        _pull(player, SAMPLE_RATE)
        assert player.wait_ready(seconds_ahead=2.5, timeout=20)
        assert player.playing is False and player.underruns == 0  # no device yet
    finally:
        player.stop()


def test_device_is_released_on_stop(tone, monkeypatch):
    monkeypatch.setenv("SDL_AUDIODRIVER", "dummy")
    pygame.mixer.quit()
    player = LiveAudio(tone, load(tone), tail_seconds=0.1)
    assert player.start()
    assert player.playing

    player.stop()

    assert not player.playing
    assert not player._process.is_alive()
