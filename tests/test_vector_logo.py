import numpy as np
import pytest

from src.psx.textures import collect, load, texture_key, unmatte
from src.psx.trace import load as load_trace
from tools.vector_logo import TEXTURES, Letter, coverage


@pytest.fixture(scope="module")
def logo():
    return [t for t in collect(load_trace("assets/bios_intro.trace")).values() if t.shape[:2] in TEXTURES]


def test_coverage_is_the_exact_area_of_each_pixel():
    square = np.array([(0.5, 0.25), (2.25, 0.25), (2.25, 2), (0.5, 2)])

    assert np.allclose(abs(coverage(square, 4, 3)), [[.375, .75, .1875, 0], [.5, 1, .25, 0], [0, 0, 0, 0]])


def test_oval_is_symmetric():
    letter = Letter([[(x, y, "oval") for x, y in ((6, 6), (54, 6), (54, 42), (6, 42))]], 0)
    drawn = letter.draw(letter.params, 10, 8)

    assert np.allclose(drawn, drawn[::-1]) and np.allclose(drawn, drawn[:, ::-1])


def test_versioned_logo_gives_the_bios_pixels_back(logo):
    hd = load("assets/bios_textures")
    assert len(logo) == 3
    for texture in logo:
        native = unmatte(texture)[..., 3] / 255
        h, w = native.shape
        big = hd[texture_key(texture)][..., 3]
        f = big.shape[0] // h
        small = big.reshape(h, f, w, f).mean(axis=(1, 3))
        assert np.sqrt(np.mean((small - native) ** 2)) < 0.025
