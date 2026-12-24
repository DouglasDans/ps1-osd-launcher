"""The colorful splashes behind the BIOS menu items, generated the way the
SCPH-5501 shell does it (function 80048E20h, ported from its disassembly).

The console doesn't store them: while the Sony screen holds after the disc
check, the shell makes six, each from random numbers. Four gouraud quads mix
a 3x3 grid of random saturated colors, and a 1-bit mask is punched out of it:
random dots, denser towards the middle, keep whatever the outside can't flood
into; a 3x3 median rounds that off and a last round of single dots splatters
it. mask() is bit-exact for the same seed (tests compare it with the BIOS).
"""

import numpy as np

WIDTH, HEIGHT = 108, 35
_SPECKS = 236

# 800783D0h
PALETTE = ((0, 0, 255), (0, 255, 0), (0, 255, 255), (255, 0, 0), (255, 0, 255), (255, 255, 0))


class BiosRand:
    """The kernel's rand() (A0h:2Fh)."""

    def __init__(self, seed: int) -> None:
        self.state = seed & 0xFFFFFFFF

    def __call__(self) -> int:
        self.state = (self.state * 0x41C64E6D + 0x3039) & 0xFFFFFFFF
        return self.state >> 16 & 0x7FFF


def _point(rand: BiosRand, w: int, h: int, x0: int, y0: int) -> tuple[int, int]:
    # the shell calls rand() once more per coordinate, only to look at its sign
    rand()
    x = rand() % w + x0
    rand()
    y = rand() % h + y0
    return x, y


def colors(rand: BiosRand) -> list[list[tuple[int, int, int]]]:
    """The 3x3 grid of corner colors, by rows."""
    return [[PALETTE[rand() % 6] for _ in range(3)] for _ in range(3)]


def mask(rand: BiosRand, w: int = WIDTH, h: int = HEIGHT) -> np.ndarray:
    """True where the banner is opaque."""
    dots = [[False] * w for _ in range(h)]
    for _ in range(w * h * 45 // 100):
        x, y = _point(rand, w - 2, h - 2, 1, 1)
        dots[y][x] = True
    for _ in range(w * h * 10 // 100):
        x, y = _point(rand, w * 6 // 8, h * 6 // 8, w // 8, h // 8)
        dots[y][x] = True

    outside = [[False] * w for _ in range(h)]
    outside[0][0] = True
    todo = [(0, 0)]
    while todo:
        x, y = todo.pop()
        for nx, ny in ((x, y - 1), (x + 1, y), (x, y + 1), (x - 1, y)):
            if 0 <= nx < w and 0 <= ny < h and not dots[ny][nx] and not outside[ny][nx]:
                outside[ny][nx] = True
                todo.append((nx, ny))

    # in place, as the shell does: later pixels see the filtered earlier ones
    for y in range(1, h - 1):
        for x in range(1, w - 1):
            near = sum(outside[j][i] for j in (y - 1, y, y + 1) for i in (x - 1, x, x + 1))
            outside[y][x] = near >= 5

    for _ in range(_SPECKS):
        x, y = _point(rand, w - 2, h - 2, 1, 1)
        outside[y][x] = False
    return ~np.array(outside)


def _gradient(grid, width: int, height: int) -> np.ndarray:
    """The four quads (two triangles each, split along the other diagonal like
    the GPU does) at any resolution, as float RGB."""
    c = np.array(grid, dtype=np.float64)
    gx = (np.arange(width) + 0.5) / width * 2
    gy = (np.arange(height) + 0.5) / height * 2
    X, Y = np.meshgrid(gx, gy)
    cx, cy = np.minimum(X.astype(int), 1), np.minimum(Y.astype(int), 1)
    u, v = (X - cx)[..., None], (Y - cy)[..., None]
    c0, c1, c2, c3 = c[cy, cx], c[cy, cx + 1], c[cy + 1, cx], c[cy + 1, cx + 1]
    first = c0 + (c1 - c0) * u + (c2 - c0) * v
    second = c3 + (c2 - c3) * (1 - u) + (c1 - c3) * (1 - v)
    return np.where(u + v <= 1, first, second)


def _smooth_mask(m: np.ndarray, width: int, height: int) -> np.ndarray:
    """The 1-bit mask at a higher resolution with rounded, antialiased edges
    (alpha 0-1). Single dots survive as round ones."""

    def weights(size: int, cells: int) -> np.ndarray:
        at = (np.arange(size) + 0.5) / size * cells - 0.5
        w = np.exp(-((at[:, None] - np.arange(cells)) ** 2) / (2 * 0.45 ** 2))
        return w / w.sum(axis=1, keepdims=True)

    h, w = m.shape
    field = weights(height, h) @ m.astype(np.float64) @ weights(width, w).T
    edge = 0.75 * w / width  # field change over about one output pixel
    t = np.clip((field - 0.42) / edge + 0.5, 0, 1)
    return t * t * (3 - 2 * t)


def generate(rand: BiosRand, width: int, height: int) -> np.ndarray:
    """A new banner as RGBA uint8 (height, width, 4)."""
    grid = colors(rand)
    alpha = _smooth_mask(mask(rand), width, height)
    rgb = _gradient(grid, width, height)
    return np.rint(np.dstack([rgb, alpha * 255])).astype(np.uint8)
