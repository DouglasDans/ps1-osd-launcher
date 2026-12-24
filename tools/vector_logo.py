"""Redraws the lettering of the Sony screen as vectors, at any resolution.

    python tools/vector_logo.py <in.trace> <out_dir>

The BIOS textures are tiny (240x48) but well antialiased, so they pin the
outlines down to a fraction of a pixel. Each letter below is a polygon of the
right shape in rough coordinates; a least-squares fit moves its lines until
the letter, rasterized at the native size, gives the BIOS pixels back. Edges
come out straight and curves smooth, which an upscaler can't guarantee.

Coordinates are in 1/6 of a texel (read off a 6x zoom). Within a letter, equal
numbers are the same line: they move together, so stems stay vertical and bars
level. A vertex (x, y, a, b) is rounded: the curve leaves the incoming edge at
the fraction `a` of its length before the vertex and joins the outgoing one at
the fraction `b` after it. Two curves that both go halfway (_H) along an edge
meet there, wherever the fit puts that point, with no flat in between; 1 is the
whole edge, and stays so. A vertex (x, y, r) has a small fillet of r texels.
An _oval is symmetric: its four curves are the same one, mirrored.
"""

import os
import sys

import numpy as np

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))

from src.psx.textures import _save, collect, texture_key, unmatte  # noqa: E402
from src.psx.trace import load  # noqa: E402

ZOOM = 6
SCALE = 8  # HD size over the native one
_STEPS = 24  # segments per curve while fitting

_ROUND = 0.5523  # handles that make a quarter of an ellipse
_H = .5  # a curve that goes halfway along its edges


def _oval(x0, y0, x1, y1):
    return [(x, y, "oval") for x, y in ((x0, y0), (x1, y0), (x1, y1), (x0, y1))]


def _bar_t(x0, x1, y0, y1, s0, s1, y2):
    return [(x0, y0), (x1, y0), (x1, y1), (s1, y1), (s1, y2), (s0, y2), (s0, y1), (x0, y1)]


def _bar_e(x0, x1, s, m, b, y0, y1, y2, y3, y4, y5):
    return [(x0, y0), (x1, y0), (x1, y1), (s, y1), (s, y2), (m, y2), (m, y3), (s, y3), (s, y4), (b, y4), (b, y5), (x0, y5)]


def _light_n(x0, x1, x2, x3, x4, x5, x6, y0, y1, y2, y3):
    return [(x0, y0), (x1, y0), (x3, y2), (x3, y0), (x4, y0), (x4, y3), (x5, y3), (x6, y1), (x6, y3), (x0, y3)]


SONY = [
    [[(280, 30), (280, 105), (247, 105), (240, 48, 1, _H), (66, 48, _H, _H), (66, 96, _H, .1), (296, 132, .3, _H),
      (296, 268, _H, _H), (85, 268, _H, 1), (48, 243), (48, 258), (10, 258), (10, 173), (47, 173), (48, 235, 1, _H),
      (236, 235, _H, _H), (236, 183, _H, .1), (4, 147, .3, _H), (4, 18, _H, _H), (215, 18, _H, 1), (247, 42), (247, 30)]],
    [_oval(343, 18, 685, 268), _oval(415, 50, 612, 237)],
    [[(715, 30), (830, 30), (980, 165), (980, 60, 1.0), (932, 60), (932, 30), (1068, 30), (1068, 60),
      (1026, 60, 1.0), (1026, 257), (980, 257), (803, 98), (803, 228, 1.0), (851, 228), (851, 257), (720, 257),
      (720, 228), (762, 228, 1.0), (762, 60, 1.0), (715, 60)]],
    [[(1092, 30), (1248, 30), (1248, 60), (1220, 60, 1.0), (1280, 133), (1337, 60, 1.0), (1308, 60), (1308, 30),
      (1435, 30), (1435, 60), (1400, 60, 1.0), (1300, 170), (1300, 228, 1.0), (1343, 228), (1343, 257),
      (1188, 257), (1188, 228), (1230, 228, 1.0), (1230, 170), (1130, 60, 1.0), (1092, 60)]],
]


def _light_r(x0, x1, x2, x3, y0, y1, y2, y3, y4, w):
    """The light R: stem, bowl and a leg that bends down from the bowl."""
    return [[(x0, y0), (x2, y0, .4, _H), (x2, y3, _H, .9), (x2 - 1.8 * w, y3), (x2 - .6 * w, y3 + .3 * w, .6, .3),
             (x2 - .4 * w, y4 - .4 * w, .2, .8), (x3, y4), (x3 - 1.5 * w, y4), (x2 - 1.7 * w, y3 + .7 * w, .5, .5),
             (x1, y3 + .7 * w), (x1, y4), (x0, y4)],
            [(x1, y1), (x2 - 1.1 * w, y1, .5, _H), (x2 - 1.1 * w, y2, _H, .5), (x1, y2)]]


COMPUTER = [
    [[(167, 358), (158, 312, 1, _H), (4, 312, _H, _H), (4, 484, _H, _H), (162, 484, _H, 1), (168, 432), (140, 432),
      (136, 468, 1, _H), (30, 468, _H, _H), (30, 328, _H, _H), (132, 328, _H, 1), (138, 358)]],
    [_oval(184, 312, 368, 484), _oval(210, 328, 342, 468)],
    [[(390, 317), (430, 317), (505, 440), (570, 317), (607, 317), (607, 478), (583, 478), (583, 345), (518, 478),
      (490, 478), (415, 345), (415, 478), (390, 478)]],
    [[(642, 317), (785, 317, .35, _H), (785, 407, _H, .35), (667, 407), (667, 478), (642, 478)],
     [(667, 335), (757, 335, .4, _H), (757, 390, _H, .4), (667, 390)]],
    [[(804, 317), (828, 317), (828, 468, .35, _H), (932, 468, _H, .35), (932, 317), (957, 317), (957, 484, .4, _H),
      (804, 484, _H, .4)]],
    [_bar_t(970, 1128, 317, 335, 1036, 1061, 478)],
    [_bar_e(1140, 1266, 1168, 1260, 1270, 317, 335, 385, 403, 460, 478)],
    _light_r(1290, 1318, 1433, 1436, 317, 335, 390, 396, 478, 24),
]

ENTERTAINMENT = [
    [_bar_e(7, 92, 25, 87, 93, 515, 528, 562, 575, 610, 623)],
    [_light_n(114, 138, 0, 200, 217, 192, 131, 515, 537, 600, 623)],
    [_bar_t(228, 337, 515, 529, 274, 290, 623)],
    [_bar_e(348, 433, 366, 428, 434, 515, 528, 562, 575, 610, 623)],
    _light_r(450, 468, 546, 549, 515, 528, 563, 568, 623, 16),
    [_bar_t(553, 662, 515, 529, 599, 615, 623)],
    [[(694, 515), (718, 515), (768, 623), (748, 623), (734, 593), (676, 593), (662, 623), (642, 623)],
     [(705, 532), (728, 580), (683, 580)]],
    [[(780, 515), (797, 515), (797, 623), (780, 623)]],
    [_light_n(816, 840, 0, 900, 918, 893, 833, 515, 537, 600, 623)],
    [[(944, 515), (972, 515), (1018, 600), (1065, 515), (1090, 515), (1090, 623), (1073, 623), (1073, 535), (1027, 623),
      (1008, 623), (960, 535), (960, 623), (944, 623)]],
    [_bar_e(1110, 1194, 1128, 1188, 1195, 515, 528, 562, 575, 610, 623)],
    [_light_n(1211, 1235, 0, 1300, 1319, 1292, 1229, 515, 537, 600, 623)],
    [_bar_t(1330, 1435, 515, 529, 1374, 1391, 623)],
]

TM = [
    [_bar_t(0, 53, 2, 10, 21, 30, 59)],
    [[(61, 2), (72, 2), (97, 46), (124, 2), (133, 2), (133, 58), (126, 58), (126, 12), (100, 58), (94, 58), (69, 12),
      (69, 58), (61, 58)]],
]

# where each word is: (texture size, first line of the texture in the coordinates above, letters)
TEXTURES = {(48, 240): (0, SONY), (60, 240): (48, COMPUTER + ENTERTAINMENT), (12, 24): (0, TM)}


class Letter:
    def __init__(self, contours, top: float) -> None:
        self.params: list[float] = []
        self.kinds: list[str] = []
        shared: dict = {}

        def var(kind, value, start):
            key = (kind, value)
            if kind in "rkf" or key not in shared:
                shared[key] = len(self.params)
                self.params.append(start)
                self.kinds.append(kind)
            return shared[key]

        self.contours = []  # per vertex: x, y, then a, b and fullness of the curve, or the fillet
        for number, c in enumerate(contours):
            vertices = []
            for v in c:
                x, y = var("x", v[0], v[0] / ZOOM), var("y", v[1], v[1] / ZOOM - top)
                if len(v) == 4:
                    vertices.append([x, y, var("r", 0, v[2]), var("r", 0, v[3]), var("k", 0, _ROUND)])
                elif v[2:] == ("oval",):
                    half = var("h", number, 0.5)
                    shared[number, "k"] = shared.get((number, "k"), None) or var("k", 0, _ROUND)
                    vertices.append([x, y, half, half, shared[number, "k"]])
                elif len(v) == 3:
                    vertices.append([x, y, var("f", v[2], v[2])])
                else:
                    vertices.append([x, y])
            self.contours.append(vertices)
        self.params = np.array(self.params)
        self.fixed = np.zeros(len(self.params), bool)
        self.meets = []  # (a of a curve, b of the previous one): they add up to 1
        for c, vertices in zip(contours, self.contours):
            for i, (v, ids) in enumerate(zip(c, vertices)):
                if len(v) != 4:
                    continue
                for value, n in zip(v[2:], ids[2:]):
                    self.fixed[n] = value == 1
                before = c[i - 1]
                if v[2] == _H and len(before) == 4 and before[3] == _H:
                    self.meets.append((ids[2], vertices[i - 1][3]))
                    self.fixed[ids[2]] = True
        self.fixed |= np.array([k == "h" for k in self.kinds])

    def outlines(self, params, steps: int = _STEPS):
        t = np.linspace(0, 1, steps + 1)[:, None]
        params = params.copy()
        for a, b in self.meets:
            params[a] = 1 - params[b]
        for c in self.contours:
            pts = np.array([[params[v[0]], params[v[1]]] for v in c])
            out = []
            for i, v in enumerate(c):
                p = pts[i]
                if len(v) == 2:
                    out.append(p[None])
                    continue
                before, after = pts[i - 1] - p, pts[(i + 1) % len(c)] - p
                if len(v) == 3:
                    a, b, k = (p + before / np.hypot(*before) * params[v[2]],
                               p + after / np.hypot(*after) * params[v[2]], _ROUND)
                else:
                    a, b, k = p + before * params[v[2]], p + after * params[v[3]], params[v[4]]
                a1, b1 = a + (p - a) * k, b + (p - b) * k
                out.append((1 - t) ** 3 * a + 3 * (1 - t) ** 2 * t * a1 + 3 * (1 - t) * t ** 2 * b1 + t ** 3 * b)
            yield np.concatenate(out)

    def draw(self, params, w: int, h: int, scale: float = 1, steps: int = _STEPS) -> np.ndarray:
        first, *holes = [abs(coverage(o * scale, w, h)) for o in self.outlines(params, steps)]
        return first - sum(holes) if holes else first


def coverage(points: np.ndarray, w: int, h: int) -> np.ndarray:
    """Exact area of each pixel inside a closed polygon (signed)."""
    acc = np.zeros((h, w + 2))
    p, q = points, np.roll(points, -1, axis=0)
    for (x0, y0), (x1, y1) in zip(p, q):
        if y0 == y1:
            continue
        sign = 1.0
        if y0 > y1:
            x0, y0, x1, y1, sign = x1, y1, x0, y0, -1.0
        slope = (x1 - x0) / (y1 - y0)
        for row in range(max(int(np.floor(y0)), 0), min(int(np.ceil(y1)), h)):
            ya, yb = max(y0, row), min(y1, row + 1)
            if yb <= ya:
                continue
            xa, xb = sorted((x0 + (ya - y0) * slope, x0 + (yb - y0) * slope))
            xa, xb = min(max(xa, 0), w), min(max(xb, 0), w)
            d = sign * (yb - ya)
            # share of the strip to the right of the edge, pixel by pixel
            i0, i1 = int(xa), int(xb)
            if i0 == i1:
                mid = (xa + xb) / 2 - i0
                acc[row, i0] += d * (1 - mid)
                acc[row, i0 + 1] += d * mid
                continue
            edges = np.concatenate([[xa], np.arange(i0 + 1, i1 + 1), [xb]])
            done = 0.0
            for j, (ea, eb) in enumerate(zip(edges, edges[1:])):
                if eb <= ea:
                    continue
                part = d * (eb - ea) / (xb - xa)
                mid = (ea + eb) / 2 - (i0 + j)
                acc[row, i0 + j] += part * (1 - mid)
                acc[row, i0 + j + 1] += part * mid
                done += part
    return np.cumsum(acc, axis=1)[:, :w]


def fit(target: np.ndarray, letters: list[Letter], sweeps: int = 3, rounds: int = 30) -> float:
    """Moves the letters' lines until they reproduce the coverage in target.
    Returns the RMS error left, in coverage (0-1)."""
    h, w = target.shape
    drawn = [l.draw(l.params, w, h) for l in letters]
    for _ in range(sweeps):
        for n, l in enumerate(letters):
            xs = [v for v, k in zip(l.params, l.kinds) if k == "x"]
            ys = [v for v, k in zip(l.params, l.kinds) if k == "y"]
            box = (slice(max(int(min(ys)) - 2, 0), int(max(ys)) + 3), slice(max(int(min(xs)) - 2, 0), int(max(xs)) + 3))
            offset = np.array([box[1].start if k == "x" else box[0].start if k == "y" else 0 for k in l.kinds])
            goal = (target - sum(d for i, d in enumerate(drawn) if i != n))[box]
            gh, gw = goal.shape
            start = l.params.copy()
            rounding, full, fillet = (np.array([k == kind for k in l.kinds]) for kind in "rkf")
            free = np.eye(len(start))[~l.fixed]
            # keeps what the pixels don't determine close to the rough drawing
            hold = np.where(rounding | full, 0.05, np.where(fillet, 0.08, 0.002))

            def residual(p):
                return np.concatenate([(l.draw(p - offset, gw, gh) - goal).ravel(), hold * (p - start)])

            p, damping = l.params.copy(), 1e-3
            r = residual(p)
            for _ in range(rounds):
                eps = 1e-4
                J = np.stack([(residual(p + eps * e) - r) / eps for e in free], axis=1)
                A, g = J.T @ J, J.T @ r
                for _ in range(6):
                    step = np.linalg.solve(A + damping * np.diag(np.diag(A) + 1e-6), -g)
                    q = p + np.clip(step, -0.5, 0.5) @ free
                    q[rounding] = np.clip(q[rounding], 0.02, 1.0)
                    q[full] = np.clip(q[full], 0.3, 0.9)
                    q[fillet] = np.clip(q[fillet], 0.0, 2.0)
                    rq = residual(q)
                    if rq @ rq < r @ r:
                        break
                    damping *= 10
                else:
                    break
                gain = r @ r - rq @ rq
                p, r, damping = q, rq, max(damping / 10, 1e-7)
                if gain < 1e-8:
                    break
            l.params = p
            drawn[n] = l.draw(p, w, h)
    return float(np.sqrt(np.mean((np.clip(sum(drawn), 0, 1) - target) ** 2)))


def redraw(rgba: np.ndarray, scale: int = SCALE) -> tuple[np.ndarray, float] | None:
    """The HD version of a texture of the logo, and the fit error; None if it isn't one."""
    h, w = rgba.shape[:2]
    if (h, w) not in TEXTURES:
        return None
    ink = unmatte(rgba)
    top, words = TEXTURES[h, w]
    letters = [Letter(c, top) for c in words]
    error = fit(ink[..., 3] / 255.0, letters)
    alpha = sum(l.draw(l.params, w * scale, h * scale, scale, steps=96) for l in letters)
    out = np.empty((h * scale, w * scale, 4), dtype=np.uint8)
    out[..., :3] = ink[ink[..., 3] > 0][0, :3]
    out[..., 3] = np.rint(np.clip(alpha, 0, 1) * 255)
    return out, error


if __name__ == "__main__":
    if len(sys.argv) != 3:
        sys.exit("usage: python tools/vector_logo.py <in.trace> <out_dir>")
    for texture in collect(load(sys.argv[1])).values():
        result = redraw(texture)
        if result is not None:
            print(_save(result[0], os.path.join(sys.argv[2], texture_key(texture) + ".png")), "rms %.4f" % result[1])
