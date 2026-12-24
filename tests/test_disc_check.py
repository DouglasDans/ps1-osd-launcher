import numpy as np
import pytest

from src.config import DEFAULT_DISC_CHECK, load_disc_check
from src.psx.replay import DISC_CHECK_TIMEOUT, audio, disc_check_field, held_audio_chunks, with_disc_check
from src.psx.spu import CYCLES_PER_SAMPLE
from src.psx.trace import CPU_HZ, MAGIC, Field, RegWrite, Trace, load, parse

FIELD = 565_000
TRACE = "assets/bios_intro.trace"


def _trace() -> Trace:
    fields = [Field(FIELD * (i + 1), [(0, i)]) for i in range(6)]
    spu = [RegWrite(FIELD, 0x180, 1), RegWrite(5 * FIELD, 0x180, 2)]
    return Trace(fields, spu, disc_check=2 * FIELD + 10)


def test_wait_is_inserted_where_the_bios_asks_the_drive():
    seconds = 1.0
    extra = round(seconds * CPU_HZ / FIELD)

    t = with_disc_check(_trace(), seconds)

    assert len(t.fields) == 6 + extra
    assert [f.gpu for f in t.fields[:3]] == [[(0, 0)], [(0, 1)], [(0, 2)]]
    assert all(f.gpu == [] for f in t.fields[3:3 + extra])
    assert [f.gpu for f in t.fields[3 + extra:]] == [[(0, 3)], [(0, 4)], [(0, 5)]]
    ends = [f.end_cycle for f in t.fields]
    assert set(np.diff(ends)) == {FIELD}


def test_only_the_sound_after_the_wait_is_delayed():
    t = with_disc_check(_trace(), 1.0)

    assert t.spu[0].cycle == FIELD
    assert t.spu[1].cycle == 5 * FIELD + round(CPU_HZ / FIELD) * FIELD


def test_bios_gives_up_on_a_drive_that_never_answers():
    assert len(with_disc_check(_trace(), 60).fields) == len(with_disc_check(_trace(), DISC_CHECK_TIMEOUT).fields)


def test_trace_without_the_mark_is_left_alone():
    t = _trace()
    t.disc_check = None

    assert with_disc_check(t, 5) is t


def test_disc_check_record_is_read():
    data = MAGIC + b"D" + (1234).to_bytes(8, "little") + b"V" + (9999).to_bytes(8, "little")

    assert parse(data).disc_check == 1234


# fields until the shell silences the jingle, booting the BIOS with these drives
@pytest.mark.parametrize("seconds, fields", [(1, 679), (4.8, 907), (9.8, 1207), (20, 1337)])
def test_cut_happens_when_the_bios_cut(seconds, fields):
    t = with_disc_check(load(TRACE), seconds)

    # the shell keys the voices off about two fields after the cut
    assert abs(len(t.fields) + 2 - fields) <= 3


@pytest.mark.parametrize("text, expected", [
    ("[bios]\ndisc_check_seconds = 7.5\n", 7.5),
    ("[bios]\ndisc_check_seconds = muito\n", DEFAULT_DISC_CHECK),
    ("[apps]\nStats = x\n", DEFAULT_DISC_CHECK),
])
def test_disc_check_comes_from_the_ini(tmp_path, text, expected):
    ini = tmp_path / "apps.ini"
    ini.write_text(text)

    assert load_disc_check(str(ini)) == expected


def test_audio_still_covers_the_longer_boot():
    short, long = _trace(), with_disc_check(_trace(), 1.0)

    assert len(audio(long, 0)) - len(audio(short, 0)) == pytest.approx(44100, abs=800)


def _held_audio(known_after: int, chunk: int = 2000) -> np.ndarray:
    """The jingle with a wait of 4 chunks that is only known after some have been rendered."""
    calls = []

    def held(pos):
        calls.append(pos)
        return None if len(calls) <= known_after else 4 * chunk

    return np.concatenate(list(held_audio_chunks(load(TRACE), held, chunk, tail_seconds=0.2)))


def test_open_ended_wait_sounds_the_same_no_matter_when_its_end_is_known():
    trace = load(TRACE)
    known, late = _held_audio(0), _held_audio(7)

    expected = trace.fields[-1].end_cycle // CYCLES_PER_SAMPLE + 4 * 2000 + int(0.2 * 44100)
    assert len(known) == len(late) == expected
    # up to where the synthesizer got ahead, bit by bit; later, the same sound
    ahead = trace.fields[disc_check_field(trace) - 1].end_cycle // CYCLES_PER_SAMPLE + 4 * 2000
    assert np.array_equal(known[:ahead], late[:ahead])
    assert np.abs(known.astype(int) - late).max() <= 2
