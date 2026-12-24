"""The SCPH-5501 shell's main menu, drawn at the screen's resolution.

Every position, size and color below is what the BIOS sends to the GPU in its
640x480 picture (recorded with tools/psxtrace, PAD=...). Nothing is a
screenshot: the background, the spheres and the title box are gradients
computed per pixel, the banners are generated on every boot with the shell's
own algorithm (src.psx.banner), and the texts use the HD version of the BIOS
font. The original has two items (y 232 and 332). A longer list shows two at a
time in those same places and scrolls; the arrows above and below, which tell
that there is more, are ours.
"""

import math

import numpy as np
import pygame

from src.display import Display
from src.psx.banner import BiosRand, generate
from src.ps1_font import PS1Font

NATIVE_W, NATIVE_H = 640, 478  # the display area starts at line 2
_TOP = 2

_LIGHT, _DARK = (0x80, 0x80, 0xFF), (0x00, 0x00, 0x20)
# gradients peak at the center of a pixel, hence the halves
_BACKGROUND = (320.5, 240.5, 290)  # center and radius
_SPHERES = ((97, 15, 104, 104), (239, 319, 120, 120), (174, 66, 79, 79), (207, 327, 59, 59))
# inside its 120x120 texture: center, radius, and the highlight's position
_SPHERE_TEXELS, _SPHERE_CENTER, _SPHERE_RADIUS, _SPHERE_LIGHT = 120, 60.5, 59.0, 48.5

ITEM_X, ITEM_Y, ITEM_SPACING = 160, 232, 100  # centers
VISIBLE_ITEMS = 2
_BANNER = (216, 70)
_TEXT_H = 24
SELECTED_SCALE = 1.25
_ARROW = (26, 13)
_ARROW_GAP = 54  # from the center of the item next to it, clear of the banner

# The layout for widescreen, in pixels of a 1920x1080 screen: the list where the
# launcher had it before the BIOS menu, and the title with a margin like its own.
_WIDE_LIST_LEFT, _WIDE_LIST_Y, _WIDE_TITLE_RIGHT = 210, 320, 100  # _Y: center of the first item
WIDE_VISIBLE_ITEMS = 3
CURSOR_SIZE = (42, 32)
_CURSOR_TEXELS = (4, 4, 28, 28)  # where the arrow is in its 31x31 texel sprite
_CURSOR_HD_BOX = (2, 2, 96, 96)  # where it is in assets/cursor.png

_TITLE_POS, _TITLE_SIZE = (452, 44), (172, 47)
_TITLE_BORDER = (57, 74, 231)
_TITLE_LIGHT, _TITLE_DARK = (50, 67, 208), (0, 0, 16)
_TITLE_TEXT = (16, 15, 143, 17)

# the BIOS lettering in its 24-line textures
_SHADOW, _SHADOW_COLOR = 2, (24, 24, 24)
_FONT_SCALE = 0.082  # HD sheet pixels -> BIOS pixels (capitals are 19 lines tall)
_LETTER_GAP, _WORD_GAP = 2.6, 11.5
_TIGHT_PAIRS = {"LA", "AY", "YA", "LY", "LT", "AT", "TA", "AV", "VA", "PA", "TO"}


def _to_surface(rgba: np.ndarray) -> pygame.Surface:
    h, w = rgba.shape[:2]
    return pygame.image.frombuffer(np.ascontiguousarray(rgba, dtype=np.uint8).tobytes(), (w, h), "RGBA")


def _mix(light, dark, t: np.ndarray) -> np.ndarray:
    t = np.clip(t, 0, 1)[..., None]
    return np.array(light) * (1 - t) + np.array(dark) * t


def _dither(shape: tuple[int, int]) -> np.ndarray:
    """Sub-level noise, so the dark gradients don't band on an 8-bit screen."""
    return np.random.default_rng(5501).random((*shape, 1))


def sphere(width: int, height: int) -> np.ndarray:
    """RGBA of a sphere: a gradient from the off-center highlight to the rim."""
    x = (np.arange(width) + 0.5) / width * _SPHERE_TEXELS
    y = (np.arange(height) + 0.5) / height * _SPHERE_TEXELS
    X, Y = np.meshgrid(x, y)
    dx, dy = X - _SPHERE_LIGHT, Y - _SPHERE_LIGHT
    dist = np.maximum(np.hypot(dx, dy), 1e-6)
    ux, uy = dx / dist, dy / dist
    # distance from the highlight to the rim along that direction
    o = _SPHERE_CENTER - _SPHERE_LIGHT
    b = ux * o + uy * o
    rim = b + np.sqrt(np.maximum(b * b - 2 * o * o + _SPHERE_RADIUS ** 2, 0))
    rgb = _mix(_LIGHT, _DARK, dist / rim) + _dither(X.shape) - 0.5
    pixel = _SPHERE_TEXELS / width
    from_rim = _SPHERE_RADIUS - np.hypot(X - _SPHERE_CENTER, Y - _SPHERE_CENTER)
    alpha = np.clip(from_rim / pixel + 0.5, 0, 1) * 255
    return np.clip(np.rint(np.dstack([rgb, alpha])), 0, 255).astype(np.uint8)


# outline of a 5 on the 164x240 box of the sheet's 3: points, and curves as (control, control, end)
_FIVE = ((28, 0), (150, 0), (150, 46), (74, 46), (71, 86), ((122, 80), (162, 108), (162, 158)),
         ((162, 212), (118, 240), (58, 240)), ((40, 240), (22, 236), (8, 230)), (17, 187),
         ((30, 193), (42, 196), (56, 196)), ((90, 196), (110, 184), (110, 160)), ((110, 134), (84, 122), (22, 132)))


def _five(three: pygame.Surface) -> pygame.Surface:
    ink = three.get_bounding_rect(min_alpha=128)
    fine = 4  # drawn larger and reduced, for smooth edges
    kx, ky = ink.w / 164 * fine, ink.h / 240 * fine
    points: list[tuple[float, float]] = []
    for step in _FIVE:
        if isinstance(step[0], tuple):
            curve = np.array((points[-1], *step), dtype=float)
            t = np.linspace(0, 1, 17)[1:, None]
            points += map(tuple, (1 - t) ** 3 * curve[0] + 3 * (1 - t) ** 2 * t * curve[1]
                          + 3 * (1 - t) * t ** 2 * curve[2] + t ** 3 * curve[3])
        else:
            points.append(step)
    big = pygame.Surface((three.get_width() * fine, three.get_height() * fine), pygame.SRCALPHA)
    big.fill((255, 255, 255, 0))
    pygame.draw.polygon(big, (255, 255, 255), [(ink.x * fine + x * kx, ink.y * fine + y * ky) for x, y in points])
    return pygame.transform.smoothscale(big, three.get_size())


Scale = tuple[float, float]  # output pixels per BIOS pixel, across and down


class Lettering:
    """Texts in the BIOS font, laid out like the shell's own textures."""

    def __init__(self, sheet_path: str, json_path: str) -> None:
        self._font = PS1Font(sheet_path, json_path)
        self._tight: dict[str, tuple[pygame.Surface, float]] = {}

    def _glyph(self, ch: str) -> pygame.Surface:
        if ch not in self._tight:
            g = self._sheet_glyph(ch)
            box = g.get_bounding_rect(min_alpha=128)
            self._tight[ch] = g.subsurface((box.x, 0, box.w, g.get_height()))
        return self._tight[ch]

    def _sheet_glyph(self, ch: str) -> pygame.Surface:
        """The sheet has no apostrophe, its hyphen is too high for capitals, and
        where the 5 should be there is another 6."""
        if ch == "5":
            return _five(self._font.glyphs["3"])
        if ch not in "'-":
            return self._font.glyphs[ch]
        source = self._font.glyphs["," if ch == "'" else "-"]
        ink, tall = source.get_bounding_rect(min_alpha=128), self._font.glyphs["H"].get_bounding_rect(min_alpha=128)
        out = pygame.Surface((source.get_width(), max(source.get_height(), tall.bottom)), pygame.SRCALPHA)
        out.blit(source, (ink.x, tall.y if ch == "'" else tall.centery - ink.h // 2), ink)
        return out

    def _layout(self, text: str) -> tuple[list[tuple[str, float]], float]:
        """Letters with their x, and the total width, in BIOS pixels."""
        placed, x, previous = [], 0.0, None
        for ch in text:
            if ch not in self._font.glyphs and ch != "'":
                if placed:
                    x += _WORD_GAP - (_LETTER_GAP if previous else 0)
                previous = None
                continue
            if previous and previous + ch in _TIGHT_PAIRS:
                x -= _LETTER_GAP - 0.4
            placed.append((ch, x))
            x += self._glyph(ch).get_width() * _FONT_SCALE + _LETTER_GAP
            previous = ch
        return placed, max(x - _LETTER_GAP, 0.0) if placed else 0.0

    def width(self, text: str) -> float:
        return self._layout(text)[1]

    def white(self, text: str, scale: Scale) -> pygame.Surface:
        """Plain white lettering."""
        placed, width = self._layout(text)
        sheet_h = max((self._glyph(ch).get_height() for ch, _ in placed), default=1)
        big = pygame.Surface((max(math.ceil(width / _FONT_SCALE), 1), sheet_h), pygame.SRCALPHA)
        big.fill((255, 255, 255, 0))
        for ch, x in placed:
            big.blit(self._glyph(ch), (round(x / _FONT_SCALE), 0), special_flags=pygame.BLEND_RGBA_MAX)
        size = (max(round(width * scale[0]), 1), max(round(sheet_h * _FONT_SCALE * scale[1]), 1))
        small = pygame.transform.smoothscale(big, size)
        small.fill((255, 255, 255, 0), special_flags=pygame.BLEND_RGBA_MAX)
        # the sheet's ink isn't fully opaque; the BIOS letters are solid white
        alpha = pygame.surfarray.pixels_alpha(small)
        alpha[:] = np.clip((alpha.astype(np.int32) - 24) * 255 // 190, 0, 255)
        del alpha
        return small

    def item(self, text: str, scale: Scale) -> pygame.Surface:
        """A menu text with its drop shadow, in a box as tall as the shell's texture."""
        front = self.white(text, scale)
        shadow = front.copy()
        shadow.fill((*_SHADOW_COLOR, 255), special_flags=pygame.BLEND_RGBA_MULT)
        off_x, off_y = round(_SHADOW * scale[0]), round(_SHADOW * scale[1])
        out = pygame.Surface((front.get_width() + off_x, round(_TEXT_H * scale[1])), pygame.SRCALPHA)
        top = round(0.7 * scale[1])  # with the sheet's own margin, capitals start at line 1
        out.blit(shadow, (off_x, off_y + top))
        out.blit(front, (0, top))
        return out


def arrow(scale: Scale, up: bool) -> pygame.Surface:
    """A white triangle with the texts' drop shadow."""
    w, h = _ARROW
    kx, ky = scale[0] * 4, scale[1] * 4  # drawn larger and reduced, for smooth edges
    base, tip = (h, 0) if up else (0, h)
    big = pygame.Surface((round((w + _SHADOW) * kx), round((h + _SHADOW) * ky)), pygame.SRCALPHA)
    big.fill((*_SHADOW_COLOR, 0))
    for d, color in ((_SHADOW, _SHADOW_COLOR), (0, (255, 255, 255))):
        pygame.draw.polygon(big, color, [((x + d) * kx, (y + d) * ky)
                                         for x, y in ((0, base), (w, base), (w / 2, tip))])
    return pygame.transform.smoothscale(big, (round((w + _SHADOW) * scale[0]), round((h + _SHADOW) * scale[1])))


class Scene:
    def __init__(self, size: tuple[int, int], names: list[str], font_sheet: str, font_json: str,
                 cursor_path: str, seed: int, stretch: bool = False,
                 use_sides: bool = False) -> None:
        """stretch fills the screen, like a 4:3 console on a widescreen TV.
        use_sides is the layout for widescreen: the list and the title over the
        sides of the 4:3 picture, and one more item."""
        self.size = size
        kx, ky = size[0] / NATIVE_W, size[1] / NATIVE_H
        self.k = (kx, ky) if stretch else (min(kx, ky),) * 2
        self.ox = (size[0] - NATIVE_W * self.k[0]) / 2
        self.oy = (size[1] - NATIVE_H * self.k[1]) / 2
        self.visible = VISIBLE_ITEMS
        self._list_at, self._title_at = (ITEM_X, ITEM_Y), _TITLE_POS  # first item's center; corner
        if use_sides:
            self.visible = WIDE_VISIBLE_ITEMS
            left, y = self._bios_xy(_WIDE_LIST_LEFT, _WIDE_LIST_Y)
            right, _ = self._bios_xy(1920 - _WIDE_TITLE_RIGHT, 0)
            self._list_at = left + _BANNER[0] / 2, y
            self._title_at = right - _TITLE_SIZE[0], _TITLE_POS[1]
        rand = BiosRand(seed)
        letters = Lettering(font_sheet, font_json)

        self.background = self._make_background()
        self._empty = self.background.copy()
        for x, y, w, h in _SPHERES:
            r = self._rect(x, y, w, h)
            self._empty.blit(_to_surface(sphere(r.w, r.h)), r)
        self._title(letters)

        banner_w, banner_h = round(_BANNER[0] * self.k[0]), round(_BANNER[1] * self.k[1])
        self._banners = [_to_surface(generate(rand, banner_w, banner_h)) for _ in names]
        selected = self.k[0] * SELECTED_SCALE, self.k[1] * SELECTED_SCALE
        self._texts = [(letters.item(n.upper(), self.k), letters.item(n.upper(), selected))
                       for n in names]
        self._cursor = self._make_cursor(cursor_path)
        self._arrows = arrow(self.k, up=True), arrow(self.k, up=False)

    # --------------------------------------------------------- coordinates

    def _xy(self, x: float, y: float) -> tuple[int, int]:
        return round(self.ox + x * self.k[0]), round(self.oy + (y - _TOP) * self.k[1])

    def _bios_xy(self, x: float, y: float) -> tuple[float, float]:
        """A position on a 1920x1080 screen, in BIOS pixels."""
        return ((x * self.size[0] / 1920 - self.ox) / self.k[0],
                (y * self.size[1] / 1080 - self.oy) / self.k[1] + _TOP)

    def _rect(self, x: float, y: float, w: float, h: float) -> pygame.Rect:
        x0, y0 = self._xy(x, y)
        x1, y1 = self._xy(x + w, y + h)
        return pygame.Rect(x0, y0, x1 - x0, y1 - y0)

    # -------------------------------------------------------- static parts

    def _make_background(self) -> pygame.Surface:
        w, h = self.size
        cx, cy, radius = _BACKGROUND
        X = (np.arange(w) + 0.5 - self.ox) / self.k[0] - cx
        Y = (np.arange(h) + 0.5 - self.oy) / self.k[1] + _TOP - cy
        t = np.hypot(X[None, :], Y[:, None]) / radius
        rgb = np.clip(np.rint(_mix(_LIGHT, _DARK, t) + _dither((h, w)) - 0.5), 0, 255).astype(np.uint8)
        return pygame.image.frombuffer(rgb.tobytes(), (w, h), "RGB")

    def _title(self, letters: Lettering) -> None:
        left, top = self._title_at
        box = self._rect(left, top, *_TITLE_SIZE)
        x = (np.arange(box.w) + 0.5) / box.w * _TITLE_SIZE[0] - _TITLE_SIZE[0] / 2
        y = (np.arange(box.h) + 0.5) / box.h * _TITLE_SIZE[1] - _TITLE_SIZE[1] / 2
        t = np.hypot(x[None, :] / 88, y[:, None] / 138)
        rgb = np.clip(np.rint(_mix(_TITLE_LIGHT, _TITLE_DARK, t)), 0, 255).astype(np.uint8)
        self._empty.blit(pygame.image.frombuffer(rgb.tobytes(), box.size, "RGB"), box)
        face = self._empty.subsurface(box).copy()
        self._empty.fill(_TITLE_BORDER, box)
        inner = pygame.Rect((0, 0), box.size).inflate(-2 * round(2 * self.k[0]), -2 * round(2 * self.k[1]))
        self._empty.blit(face, inner.move(box.topleft), inner)
        tx, ty, tw, th = _TITLE_TEXT
        fit = tw / letters.width("MAIN MENU")
        text = letters.white("MAIN MENU", (self.k[0] * fit, self.k[1] * fit))
        ink = text.get_bounding_rect(min_alpha=128)
        area = self._rect(left + tx, top + ty, tw, th)
        self._empty.blit(text, (area.x - ink.x, area.centery - ink.centery))

    def _make_cursor(self, path: str) -> tuple[pygame.Surface, tuple[float, float]]:
        """The HD arrow at the size the BIOS shows it, and its offset in the sprite."""
        sx, sy = CURSOR_SIZE[0] / 31, CURSOR_SIZE[1] / 31
        u0, v0, u1, v1 = _CURSOR_TEXELS
        arrow = pygame.image.load(path).subsurface(_CURSOR_HD_BOX)
        size = (round((u1 - u0) * sx * self.k[0]), round((v1 - v0) * sy * self.k[1]))
        return pygame.transform.smoothscale(arrow, size), (u0 * sx, v0 * sy)

    # ------------------------------------------------------------- drawing

    def draw(self, display: Display, *, first: int = 0, grown: int | None = None,
             cursor: tuple[float, float] | None = None, shift: float = 0.0,
             dim: tuple[int, int] | None = None) -> None:
        """The menu with the items from `first` on.

        grown: the item in the selected size. cursor: the sprite's position in
        BIOS pixels, for a list where the BIOS has it. shift: vertical offset of
        the list while it scrolls; the item that leaves and the one that comes in
        fade on the way.
        dim: (item, 0-128), brightness of a confirmed item's text."""
        display.image(self._empty, (0, 0))
        item_x, item_y = self._list_at
        last = first + self.visible - 1
        rows = []  # (item, y, opacity)
        for i in range(max(first - 1, 0), min(last + 2, len(self._texts))):
            row = i - first + shift / ITEM_SPACING
            opacity = 1 - max(-row, row - (self.visible - 1), 0)
            if opacity > 0:
                rows.append((i, item_y + row * ITEM_SPACING, round(opacity * 255)))
        for i, y, opacity in rows:
            display.image(self._banners[i], self._xy(item_x - _BANNER[0] / 2, y - _BANNER[1] / 2 - 1), opacity)
        for i, y, opacity in rows:
            text = self._texts[i][i == grown]
            level = min(dim[1] * 2, 255) if dim is not None and dim[0] == i else 255
            x, cy = self._xy(item_x + 0.5, y)
            display.image(text, (x - text.get_width() // 2, cy - text.get_height() // 2), opacity, level)
        up, down = self._arrows
        up_y, down_y = item_y - _ARROW_GAP, item_y + (self.visible - 1) * ITEM_SPACING + _ARROW_GAP
        for image, y, more in ((up, up_y, first > 0), (down, down_y, last < len(self._texts) - 1)):
            if more and not shift:  # out of the way of the items that scroll by
                display.image(image, self._xy(item_x - _ARROW[0] / 2, y - _ARROW[1] / 2))
        if cursor is not None:
            arrow_image, (dx, dy) = self._cursor
            display.image(arrow_image, self._xy(cursor[0] + item_x - ITEM_X + dx, cursor[1] + item_y - ITEM_Y + dy))
