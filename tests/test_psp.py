import os
import random
import struct
import zlib

import pytest

from src import psp

ICON = b"\x89PNG\r\n\x1a\n" + random.Random(1).randbytes(3000)  # two sectors
CHD = os.path.join(os.path.dirname(__file__), "data", "psp.chd")


def _entry(name: bytes, sector: int, size: int) -> bytes:
    length = 33 + len(name) + (len(name) + 1) % 2
    return struct.pack("<BBI4xI4x14xB", length, 0, sector, size, len(name))[:32] + bytes([len(name)]) + name.ljust(
        length - 33, b"\0")


def make_iso() -> bytes:
    """A disc with PSP_GAME/ICON0.PNG. tests/data/psp.chd is this one, by chdman createdvd."""
    sectors = [bytes(2048)] * 16
    sectors.append((b"\1CD001\1".ljust(156, b"\0") + _entry(b"\0", 18, 2048)).ljust(2048, b"\0"))
    sectors.append(b"\xffCD001\1".ljust(2048, b"\0"))
    sectors.append((_entry(b"\0", 18, 2048) + _entry(b"\1", 18, 2048) + _entry(b"PSP_GAME", 20, 4096)).ljust(2048, b"\0"))
    sectors.append(random.Random(2).randbytes(2048))
    sectors.append(_entry(b"PARAM.SFO;1", 19, 2048).ljust(2048, b"\0"))  # the listing goes on in the next sector
    sectors.append(_entry(b"ICON0.PNG;1", 30, len(ICON)).ljust(2048, b"\0"))
    sectors += [bytes(2048)] * (30 - len(sectors))
    sectors += [ICON[:2048], ICON[2048:].ljust(2048, b"\0")]
    sectors += [b"text " * 409 + b"end"] * 3 + [bytes(2048)] * 40
    return b"".join(sectors)


def make_cso(iso: bytes) -> bytes:
    blocks, index = [], []
    at = 24 + 4 * (len(iso) // 2048 + 1)
    for i in range(0, len(iso), 2048):
        packer = zlib.compressobj(9, zlib.DEFLATED, -15)
        data = packer.compress(iso[i:i + 2048]) + packer.flush()
        plain = len(data) >= 2048
        data = iso[i:i + 2048] if plain else data
        index.append(at | plain << 31)
        blocks.append(data)
        at += len(data)
    index.append(at)
    header = struct.pack("<4sIQIBB2x", b"CISO", 24, len(iso), 2048, 1, 0)
    return header + struct.pack(f"<{len(index)}I", *index) + b"".join(blocks)


def _icon_of(tmp_path, data: bytes) -> bytes | None:
    (tmp_path / "game").write_bytes(data)
    return psp.icon(str(tmp_path / "game"))


def test_iso(tmp_path):
    assert _icon_of(tmp_path, make_iso()) == ICON


def test_cso(tmp_path):
    assert _icon_of(tmp_path, make_cso(make_iso())) == ICON


def test_chd():
    assert psp.icon(CHD) == ICON


def test_chd_is_the_same_as_the_disc():
    iso = make_iso()
    with open(CHD, "rb") as f:
        chd = psp._Chd(f)
        assert b"".join(chd.read(i) for i in range(len(iso) // 2048)) == iso


def test_pbp(tmp_path):
    offsets = [40, 44, 44 + len(ICON)] + [44 + len(ICON)] * 5
    header = b"\0PBP" + struct.pack("<I8I", 0x10000, *offsets)
    assert _icon_of(tmp_path, header + b"SFO." + ICON + b"rest") == ICON


def test_disc_without_an_icon(tmp_path):
    assert _icon_of(tmp_path, make_iso().replace(b"ICON0.PNG", b"OTHER.PNG")) is None


@pytest.mark.parametrize("data", [b"", b"not a disc", make_iso()[:40000], make_cso(make_iso())[:400]])
def test_unreadable_file(tmp_path, data):
    assert not _icon_of(tmp_path, data)


@pytest.mark.parametrize("size", [60, 130, 900])
def test_truncated_chd(tmp_path, size):
    with open(CHD, "rb") as f:
        assert not _icon_of(tmp_path, f.read(size))
