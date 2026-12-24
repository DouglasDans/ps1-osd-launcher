import hashlib

import numpy as np

from src.psx import banner
from src.psx.banner import BiosRand


def _digest(mask: np.ndarray) -> str:
    return hashlib.sha1(np.packbits(mask).tobytes()).hexdigest()


def test_banners_match_the_ones_the_bios_generated():
    # digests of the textures a SCPH-5501 uploaded for "MEMORY CARD" and
    # "CD PLAYER"; the seed is the kernel's rand() state before the first one
    rand = BiosRand(0xEEEEED0B)

    first = banner.colors(rand), banner.mask(rand)
    second = banner.colors(rand), banner.mask(rand)

    assert _digest(first[1]) == "5a0b613b556d5195fbe019e1d1cd9320fb047689"
    assert _digest(second[1]) == "9a72867e94e47c79ac6fa2d3d25ed4554f13c520"
    assert first[0][0] == [(0, 0, 255), (255, 255, 0), (0, 0, 255)]
    assert second[0][2] == [(0, 255, 0), (255, 0, 255), (255, 0, 255)]


def test_hd_banner_keeps_the_shape_of_the_native_one():
    native = banner.mask(_after_colors(7))
    hd = banner.generate(BiosRand(7), banner.WIDTH * 4, banner.HEIGHT * 4)

    centers = hd[2::4, 2::4, 3] > 127
    assert hd.shape == (140, 432, 4)
    assert (centers == native).mean() > 0.95


def _after_colors(seed: int) -> BiosRand:
    rand = BiosRand(seed)
    banner.colors(rand)
    return rand


def test_gradient_has_the_grid_colors_at_its_corners():
    grid = banner.colors(BiosRand(3))
    rgb = banner._gradient(grid, 432, 140)

    assert np.abs(rgb[0, 0] - grid[0][0]).max() < 6
    assert np.abs(rgb[-1, -1] - grid[2][2]).max() < 6
    assert np.abs(rgb[70, 216] - grid[1][1]).max() < 6
