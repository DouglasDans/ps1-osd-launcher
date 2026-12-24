"""The icon a PSP game shows on the XMB: PSP_GAME/ICON0.PNG inside its disc.

Reads .iso, .cso, .pbp and .chd files, only the few blocks that are needed.
"""

import logging
import lzma
import struct
import zlib
from collections.abc import Callable, Iterator

log = logging.getLogger("ps1.psp")

_SECTOR = 2048
_MAX_ICON = 4 << 20  # nothing sane is larger; protects from a corrupt size


def icon(path: str) -> bytes | None:
    """The PNG, or None if the file has none or can't be read."""
    try:
        with open(path, "rb") as f:
            magic = f.read(8)
            if magic[:4] == b"\0PBP":
                return _pbp_icon(f)
            if magic == b"MComprHD":
                read = _Chd(f).read
            elif magic[:4] == b"CISO":
                read = _cso(f)
            else:
                def read(sector: int) -> bytes:
                    f.seek(sector * _SECTOR)
                    return f.read(_SECTOR)
            return _iso_file(read, "PSP_GAME", "ICON0.PNG")
    except (OSError, ValueError, IndexError, struct.error, zlib.error, lzma.LZMAError) as error:
        log.warning("Ícone ilegível: %s (%s)", path, error)
        return None


def _pbp_icon(f) -> bytes | None:
    f.seek(8)
    start, end = struct.unpack("<8I", f.read(32))[1:3]  # the parts are in a fixed order: PARAM.SFO, ICON0.PNG...
    f.seek(start)
    return f.read(min(end - start, _MAX_ICON)) if end > start else None


# ----------------------------------------------------------------- ISO 9660


def _iso_file(read: Callable[[int], bytes], *names: str) -> bytes | None:
    volume = read(16)
    if volume[1:6] != b"CD001":
        raise ValueError("não é um disco ISO 9660")
    entry = volume[156:190]
    for name in names:
        listing = _extent(read, entry)
        entry = next((e for e in _entries(listing) if e[33:33 + e[32]].split(b";")[0] == name.encode()), None)
        if entry is None:
            return None
    return _extent(read, entry)


def _extent(read: Callable[[int], bytes], entry: bytes) -> bytes:
    first, size = struct.unpack_from("<I4xI", entry, 2)
    if size > _MAX_ICON:
        raise ValueError(f"tamanho inesperado: {size}")
    return b"".join(read(first + i) for i in range((size + _SECTOR - 1) // _SECTOR))[:size]


def _entries(listing: bytes) -> Iterator[bytes]:
    at = 0
    while at < len(listing):
        length = listing[at]
        if length:
            yield listing[at:at + length]
            at += length
        else:  # entries don't cross sectors
            at = (at // _SECTOR + 1) * _SECTOR


# --------------------------------------------------------------------- CSO


def _cso(f) -> Callable[[int], bytes]:
    f.seek(8)
    _, block, _, align = struct.unpack("<QIBB", f.read(14))
    if block != _SECTOR:
        raise ValueError(f"CSO com blocos de {block}")

    def read(sector: int) -> bytes:
        f.seek(24 + 4 * sector)
        start, end = struct.unpack("<2I", f.read(8))
        at = (start & 0x7FFFFFFF) << align
        f.seek(at)
        data = f.read(((end & 0x7FFFFFFF) << align) - at)
        return data[:block] if start >> 31 else zlib.decompressobj(-15).decompress(data, block)
    return read


# --------------------------------------------------------------------- CHD


class _Bits:
    def __init__(self, data: bytes) -> None:
        self._data, self._at = data, 0

    def peek(self, count: int) -> int:
        first = self._at >> 3
        chunk = int.from_bytes(self._data[first:first + 8].ljust(8, b"\0"), "big")
        return chunk >> (64 - (self._at & 7) - count) & ((1 << count) - 1)

    def skip(self, count: int) -> None:
        self._at += count
        if self._at > len(self._data) * 8:
            raise ValueError("mapa do CHD incompleto")

    def read(self, count: int) -> int:
        value = self.peek(count)
        self.skip(count)
        return value


class _Chd:
    """MAME's compressed disc image, version 5, as chdman's createdvd makes it."""

    # what each hunk of the map is
    _NONE, _SELF, _PARENT, _RLE_SMALL, _RLE_LARGE, _SELF_0, _SELF_1 = range(4, 11)
    _CODE_BITS = 8

    def __init__(self, f) -> None:
        self._f = f
        f.seek(12)
        version, *_ = struct.unpack(">I", f.read(4))
        if version != 5:
            raise ValueError(f"CHD versão {version}")
        self._codecs = struct.unpack(">4s4s4s4s", f.read(16))
        size, map_at, _, self._hunk, unit = struct.unpack(">QQQII", f.read(32))
        if self._codecs[0] == bytes(4) or unit != _SECTOR or self._hunk % _SECTOR:
            raise ValueError("CHD que não é de DVD")
        self._count = (size + self._hunk - 1) // self._hunk
        f.seek(map_at)
        length, first, _, *self._widths = struct.unpack(">I6sHBBBx", f.read(16))
        self._bits = _Bits(f.read(length))
        self._next = int.from_bytes(first, "big")
        self._last_self = 0
        self._types = self._read_types()
        self._map: list[tuple[int, int, int]] = []  # (type, offset, length), read as far as needed

    def _read_types(self) -> bytearray:
        """The first part of the map: a Huffman code for each hunk, with runs."""
        bits, widths = self._bits, []
        while len(widths) < 16:
            width = bits.read(4)
            if width == 1:  # escape: a real 1, or a run
                width = bits.read(4)
                if width != 1:
                    widths += [width] * (bits.read(4) + 3)
                    continue
            widths.append(width)
        table = self._huffman(widths[:16])

        def symbol() -> int:
            value, width = table[bits.peek(self._CODE_BITS)]
            bits.skip(width)
            return value

        types, last = bytearray(), 0
        while len(types) < self._count:
            value = symbol()
            if value == self._RLE_SMALL:
                types += bytes([last]) * (3 + symbol())
            elif value == self._RLE_LARGE:
                run = symbol() << 4
                types += bytes([last]) * (19 + run + symbol())
            else:
                last = value
                types.append(value)
        return types[:self._count]

    def _huffman(self, widths: list[int]) -> list[tuple[int, int]]:
        """(symbol, width) for each possible value of the next _CODE_BITS bits."""
        table = [(0, 1)] * (1 << self._CODE_BITS)
        at = 0
        for width in range(self._CODE_BITS, 0, -1):  # the longest codes come first
            for value, own in enumerate(widths):
                if own == width:
                    span = 1 << (self._CODE_BITS - width)
                    table[at:at + span] = [(value, width)] * span
                    at += span
        return table

    def _entry(self, hunk: int) -> tuple[int, int, int]:
        length_bits, self_bits, _ = self._widths
        while len(self._map) <= hunk:
            kind, bits = self._types[len(self._map)], self._bits
            if kind <= self._NONE:
                length = self._hunk if kind == self._NONE else bits.read(length_bits)
                bits.skip(16)  # CRC
                self._map.append((kind, self._next, length))
                self._next += length
            elif kind in (self._SELF, self._SELF_0, self._SELF_1):
                if kind == self._SELF:
                    self._last_self = bits.read(self_bits)
                elif kind == self._SELF_1:
                    self._last_self += 1
                self._map.append((self._SELF, self._last_self, 0))
            else:
                raise ValueError("CHD que depende de outro")
        return self._map[hunk]

    def _read_hunk(self, hunk: int) -> bytes:
        kind, offset, length = self._entry(hunk)
        if kind == self._SELF:
            if offset >= hunk:
                raise ValueError("mapa do CHD inválido")
            return self._read_hunk(offset)
        self._f.seek(offset)
        data = self._f.read(length)
        if kind == self._NONE:
            return data
        codec = self._codecs[kind]
        if codec == b"lzma":
            settings = {"id": lzma.FILTER_LZMA1, "lc": 3, "lp": 0, "pb": 2, "dict_size": 1 << 20}
            return lzma.LZMADecompressor(lzma.FORMAT_RAW, filters=[settings]).decompress(data, self._hunk)
        if codec == b"zlib":
            return zlib.decompressobj(-15).decompress(data, self._hunk)
        raise ValueError(f"compressão {codec!r} do CHD")

    def read(self, sector: int) -> bytes:
        hunk, at = divmod(sector * _SECTOR, self._hunk)
        return self._read_hunk(hunk)[at:at + _SECTOR]
