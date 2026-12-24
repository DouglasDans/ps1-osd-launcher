"""The game library's picture, after the memory card screen of the BIOS shell.

The cards at the top are the systems, the blocks between the little spheres are
the games, and the bar below has the name of the one selected, like the save's.
The discs of a game are listed in a window made like the bar.
It is laid out in pixels of a 1920x1080 screen, over the shell's background.
"""

import hashlib
import io
import logging
import os
from collections.abc import Callable

import pygame

from src import bios_shell, psp
from src.bios_shell import CURSOR_SIZE, Lettering, Scene, _to_surface, sphere
from src.display import Display
from src.games import Game, System
from src.psx.banner import BiosRand, generate

log = logging.getLogger("ps1.library")

COLUMNS, ROWS, TABS = 7, 3, 3  # what fits on the screen
CELL = 214
_LEFT, _TOP, _RIGHT = 211, 222, 211 + COLUMNS * CELL
_COVER, _COVER_SELECTED = 168, 204
_TAB_Y, _TAB_SPACING, _TAB_SIZE = 125, 558, (400, 118)
_FIRST_TAB_X = _LEFT + 191
_OTHER_OPACITY, _OTHER_SIZE = 0.4, 0.72  # of the systems and discs that aren't selected
_BAR = (_LEFT, 918, _RIGHT - _LEFT, 76)
_BAR_COLOR = (57, 57, 140)
_WINDOW_W, _WINDOW_HEAD, _WINDOW_FOOT = 1080, 130, 50  # around the list of discs
_DISC_H, _DISC_BANNER = 108, (640, 92)
_DISC_CURSOR = 14  # below the middle of the name, which stays readable
_DISCS_H = 700  # the most the list takes; more discs than fit get closer
_SHADE = 90  # how dark the rest gets behind the window
_PEG, _BAR_PEG = 16, 32  # spheres at the corners of the blocks and of the bar
_CACHE = os.path.expanduser("~/.cache/ps1-osd-laucher/covers")


class LibraryScene:
    def __init__(self, scene: Scene, font_sheet: str, font_json: str, seed: int, cache: str = _CACHE) -> None:
        self.background = scene.background
        self._cursor = scene._cursor
        self._k = scene.k
        w, h = scene.size
        self._u = min(w / 1920, h / 1080)
        self._ox, self._oy = (w - 1920 * self._u) / 2, (h - 1080 * self._u) / 2
        self._letters = Lettering(font_sheet, font_json)
        self._rand = BiosRand(seed)
        self._cache_dir = cache
        self._bar = pygame.Surface(self._size(_BAR[2], _BAR[3]))
        self._bar.fill(_BAR_COLOR)
        self._shade, self._panel = pygame.Surface((1, 1)), pygame.Surface((1, 1))  # stretched
        self._panel.fill(_BAR_COLOR)
        self._pegs = {d: _to_surface(sphere(*self._size(d, d))) for d in (_PEG, _BAR_PEG)}
        self._up, self._down = (bios_shell.arrow((2.26 * self._u,) * 2, up) for up in (True, False))
        self._back, self._next = (pygame.transform.rotate(self._flat_arrow(), a) for a in (90, -90))
        # pictures that last as long as the scene, so the display keeps few textures
        self._texts: dict[tuple, pygame.Surface] = {}
        self._banners: dict[str, pygame.Surface] = {}
        self._covers: dict[str, tuple[pygame.Surface, pygame.Surface]] = {}
        self._disc_banner = _to_surface(generate(self._rand, *self._size(*_DISC_BANNER)))  # slow, so not on opening

    def _flat_arrow(self) -> pygame.Surface:
        """The list's arrow without the shadow, which would turn with it."""
        w, h = self._size(44, 22)
        big = pygame.Surface((w * 4, h * 4), pygame.SRCALPHA)
        big.fill((255, 255, 255, 0))
        pygame.draw.polygon(big, (255, 255, 255), [(0, h * 4), (w * 4, h * 4), (w * 2, 0)])
        return pygame.transform.smoothscale(big, (w, h))

    # ------------------------------------------------------------ geometry

    def _size(self, w: float, h: float) -> tuple[int, int]:
        return max(round(w * self._u), 1), max(round(h * self._u), 1)

    def _xy(self, x: float, y: float) -> tuple[int, int]:
        return round(self._ox + x * self._u), round(self._oy + y * self._u)

    def _center(self, display: Display, image: pygame.Surface, x: float, y: float, opacity: int = 255,
                level: int = 255, scale: float = 1.0) -> None:
        cx, cy = self._xy(x, y)
        w, h = image.get_size()
        if scale != 1:
            w, h = max(round(w * scale), 1), max(round(h * scale), 1)
        display.image(image, (cx - w // 2, cy - h // 2), opacity, level, (w, h))

    # ------------------------------------------------------------ pictures

    def _text(self, text: str, scale: float, width: float) -> pygame.Surface:
        """Lettering trimmed to its ink; scale 1 is the menu's, less if it wouldn't fit."""
        key = text, scale, width
        if key not in self._texts:
            k = 2.26 * scale
            k = min(k, width / max(self._letters.width(text.upper()), 1)) * self._u
            image = self._letters.item(text.upper(), (k, k))
            box = image.get_bounding_rect()
            self._texts[key] = image.subsurface(box).copy() if box.w else image
        return self._texts[key]

    def _banner(self, name: str) -> pygame.Surface:
        if name not in self._banners:
            self._banners[name] = _to_surface(generate(self._rand, *self._size(*_TAB_SIZE)))
        return self._banners[name]

    def loaded(self, game: Game) -> bool:
        return game.path in self._covers

    def load(self, game: Game) -> None:
        """Reads a game's cover. The first time takes a while: they are large pictures."""
        side = self._size(_COVER_SELECTED, 1)[0]
        image = self._read_cover(game.path, side, psp.icon) if game.has_icon else None
        if image is None and game.cover:
            image = self._read_cover(game.cover, side)
        self._covers[game.path] = self._pair(image or self._block(game.title, side), shadow=image is not None)

    def _pair(self, image: pygame.Surface, shadow: bool) -> tuple[pygame.Surface, pygame.Surface]:
        ratio = _COVER / _COVER_SELECTED
        size = max(round(image.get_width() * ratio), 1), max(round(image.get_height() * ratio), 1)
        pair = pygame.transform.smoothscale(image, size), image
        return (self._shadowed(pair[0]), self._shadowed(pair[1])) if shadow else pair

    def _shadowed(self, image: pygame.Surface) -> pygame.Surface:
        off = self._size(5, 1)[0]
        w, h = image.get_size()
        out = pygame.Surface((w + 2 * off, h + 2 * off), pygame.SRCALPHA)  # even, to stay centered
        out.fill((16, 16, 24, 255), (2 * off, 2 * off, w, h))
        out.fill((0, 0, 0, 0), (off, off, w, h))
        out.blit(image, (off, off))
        return out

    def _read_cover(self, path: str, side: int,
                    extract: Callable[[str], bytes | None] | None = None) -> pygame.Surface | None:
        """extract: gets the picture out of a file that isn't one."""
        try:
            stamp = f"{path}|{os.path.getmtime(path)}|{side}"
            cached = os.path.join(self._cache_dir, hashlib.sha1(stamp.encode()).hexdigest() + ".png")
            if os.path.exists(cached):
                return pygame.image.load(cached)
            source: str | io.BytesIO = path
            if extract:
                data = extract(path)
                if not data:
                    return None
                source = io.BytesIO(data)
            image = pygame.image.load(source)
            # scaling would leave an opaque picture slightly transparent
            image = image.convert(32, pygame.SRCALPHA) if image.get_flags() & pygame.SRCALPHA else image.convert(24)
        except (pygame.error, OSError):
            log.warning("Capa ilegível: %s", path)
            return None
        scale = side / max(image.get_size())
        size = max(round(image.get_width() * scale), 1), max(round(image.get_height() * scale), 1)
        image = pygame.transform.smoothscale(image, size)
        try:
            os.makedirs(self._cache_dir, exist_ok=True)
            pygame.image.save(image, cached + ".tmp.png")
            os.replace(cached + ".tmp.png", cached)
        except (pygame.error, OSError):
            log.warning("Cache de capas indisponível: %s", self._cache_dir)
        return image

    def _block(self, title: str, side: int) -> pygame.Surface:
        """What a game without a cover shows: its name over a banner of its own."""
        block = pygame.Surface((side, side), pygame.SRCALPHA)
        block.blit(_to_surface(generate(self._rand, side, round(side * 0.8))), (0, round(side * 0.1)))
        lines = _wrap(title, 12)[:4]
        for i, line in enumerate(lines):
            image = self._text(line, 0.5, _COVER_SELECTED - 8)
            y = side / 2 + (i - (len(lines) - 1) / 2) * side * 0.19
            block.blit(image, ((side - image.get_width()) // 2, round(y - image.get_height() / 2)))
        return block

    # ------------------------------------------------------------- drawing

    def draw(self, display: Display, systems: list[System], *, system: int, selected: int, first_row: int,
             tab_shift: float = 0.0, row_shift: float = 0.0, window: float = 0.0, disc: int = 0,
             level: int = 255) -> None:
        """tab_shift and row_shift: how far the scroll still has to go, in tabs
        and rows. window: how open the window with the discs is, and disc the one
        selected there. level: brightness of the game that is being opened."""
        display.image(self.background, (0, 0))
        self._draw_tabs(display, systems, system, tab_shift)

        games = systems[system].games
        for row in range(ROWS + 1):
            for column in range(COLUMNS + 1):
                self._center(display, self._pegs[_PEG], _LEFT + column * CELL, _TOP + row * CELL)
        for i in range(max((first_row - 1) * COLUMNS, 0), min((first_row + ROWS + 1) * COLUMNS, len(games))):
            if i != selected:
                self._draw_game(display, games[i], i, first_row, row_shift, 0, 255)
        self._draw_game(display, games[selected], selected, first_row, row_shift, 1, level)
        if not row_shift:
            if first_row > 0:
                self._center(display, self._up, _RIGHT + 60, _TOP + CELL / 2)
            if (first_row + ROWS) * COLUMNS < len(games):
                self._center(display, self._down, _RIGHT + 60, _TOP + (ROWS - 0.5) * CELL)

        x, y, w, h = _BAR
        display.image(self._bar, self._xy(x, y))
        for px in (x, x + w):
            for py in (y, y + h):
                self._center(display, self._pegs[_BAR_PEG], px, py)
        count = self._text(f"{selected + 1}/{len(games)}", 0.8, 200)
        title = self._text(games[selected].title, 0.8, w - 330)
        middle = self._xy(0, y + h / 2)[1]
        display.image(title, (self._xy(x + 34, 0)[0], middle - title.get_height() // 2), 255, level)
        display.image(count, (self._xy(x + w - 34, 0)[0] - count.get_width(), middle - count.get_height() // 2))

        if games[selected].discs:  # even closed, so that its pictures are ready to open
            self._draw_window(display, games[selected], disc, window)
        if level == 255 and not window:
            column, row = selected % COLUMNS, selected // COLUMNS - first_row + row_shift
            self._draw_cursor(display, _LEFT + (column + 0.5) * CELL, _TOP + (row + 0.5) * CELL + 40)

    def _draw_cursor(self, display: Display, x: float, y: float, opacity: int = 255) -> None:
        image, (dx, dy) = self._cursor
        cx, cy = self._xy(x, y)
        display.image(image, (cx + round(dx * self._k[0]), cy + round(dy * self._k[1])), opacity)

    def _draw_window(self, display: Display, game: Game, disc: int, opening: float) -> None:
        """The game's name and cover, and its discs to choose from. It opens from
        the middle, and what is in it shows up once there is room."""
        display.image(self._shade, (0, 0), round(_SHADE * opening), 255, display.size)
        opening = 1 - (1 - opening) ** 2  # slows down as it gets there

        spacing = min(_DISC_H, _DISCS_H / len(game.discs))
        listed = max(spacing * len(game.discs), _COVER_SELECTED + 20)  # at least the cover's
        w, h = _WINDOW_W, _WINDOW_HEAD + listed + _WINDOW_FOOT
        x, y = (1920 - w) / 2, (1080 - h) / 2
        half = h / 2 * opening
        solid = min(round(255 * opening * 3), 255)
        display.image(self._panel, self._xy(x, 540 - half), solid, 255, self._size(w, 2 * half))
        for px in (x, x + w):
            for py in (540 - half, 540 + half):
                self._center(display, self._pegs[_BAR_PEG], px, py, solid)

        opacity = round(255 * max(opening * 4 - 3, 0))
        self._center(display, self._text(game.title, 1.0, w - 120), 960, y + _WINDOW_HEAD / 2 + 5, opacity)
        middle = y + _WINDOW_HEAD + listed / 2
        if self.loaded(game):
            self._center(display, self._covers[game.path][1], x + 190, middle, opacity)
        list_x = x + w - 60 - _DISC_BANNER[0] / 2
        for i, each in enumerate(game.discs):
            row_y = middle + (i - (len(game.discs) - 1) / 2) * spacing
            light, scale = (1, 1) if i == disc else (_OTHER_OPACITY, _OTHER_SIZE)
            text = self._text(each.label, 1.0, _DISC_BANNER[0] - 150)
            for image in (self._disc_banner, text):
                self._center(display, image, list_x, row_y, round(opacity * light), 255, scale)
            if i == disc:  # like the menu's: in the middle, however long the name is
                self._draw_cursor(display, list_x, row_y + _DISC_CURSOR, opacity)

    def _draw_tabs(self, display: Display, systems: list[System], system: int, shift: float) -> None:
        """The selected system is always in the middle; the others, smaller and dimmer, slide past it."""
        first = system - TABS // 2
        for i in range(max(first - 1, 0), min(first + TABS + 1, len(systems))):
            place = i - first + shift
            away = min(abs(place - TABS // 2), 1)
            scale = 1 - (1 - _OTHER_SIZE) * away
            opacity = round(255 * (1 - (1 - _OTHER_OPACITY) * away) * (1 - max(-place, place - (TABS - 1), 0)))
            if opacity <= 0:
                continue
            x, name = _FIRST_TAB_X + place * _TAB_SPACING, systems[i].name
            for image in (self._banner(name), self._text(name, 1.12, 384)):
                self._center(display, image, x, _TAB_Y, opacity, 255, scale)
        if not shift:
            if first > 0:
                self._center(display, self._back, _LEFT - 55, _TAB_Y)
            if first + TABS < len(systems):
                self._center(display, self._next, _RIGHT + 55, _TAB_Y)

    def _draw_game(self, display: Display, game: Game, i: int, first_row: int, shift: float,
                   size: int, level: int) -> None:
        row = i // COLUMNS - first_row + shift
        opacity = round(255 * (1 - max(-row, row - (ROWS - 1), 0)))
        if opacity <= 0 or not self.loaded(game):
            return
        self._center(display, self._covers[game.path][size], _LEFT + (i % COLUMNS + 0.5) * CELL,
                     _TOP + (row + 0.5) * CELL, opacity, level)


def _wrap(text: str, length: int) -> list[str]:
    lines = [""]
    for word in text.split():
        if lines[-1] and len(lines[-1]) + 1 + len(word) > length:
            lines.append("")
        lines[-1] = f"{lines[-1]} {word}".strip()
    return lines
