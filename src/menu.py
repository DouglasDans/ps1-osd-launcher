"""The launcher's menu: the BIOS shell's behavior with our apps as its items.

What was measured on the SCPH-5501 (tools/psxtrace, one step per field):
a move takes the cursor along at once and the text grows one field later;
the ends of the list don't wrap; any of the four face buttons confirms, the
cursor disappears and the text fades to black in 30 fields; then only the
background is left. The BIOS menu makes no sound.
"""

import logging
import os
import re
import shutil
import subprocess
import sys
import time

import pygame

from src import bios_shell, controller, games, library
from src.controller import Action
from src.display import Display, open_display
from src.library_shell import LibraryScene

log = logging.getLogger("ps1.menu")

IS_PI = os.path.exists("/dev/fb0")

PS1_FONT_SHEET = "assets/ps1_font_sheet.png"
PS1_FONT_JSON = "assets/ps1_font.json"
CURSOR_PATH = "assets/cursor.png"

GAMES_INI = "games.ini"
GAMES = "@games"  # apps.ini: the item that opens the library instead of a command

WIDTH, HEIGHT = 1920, 1080
FIELDS_PER_SECOND = 60

CURSOR_Y_OVERLAP_RATIO = 0.47  # the BIOS cursor starts 15 lines above the text's bottom
FADE_START, FADE_STEP = 0x74, 4  # text brightness (0x80 = normal)
BACKGROUND_FIELDS = 32  # background alone before the items show up
DISPLAY_TIMEOUT = 10  # seconds to get the screen back from an app
SLIDE_FIELDS = 7  # list scroll; ours, the BIOS list never scrolls


def _cursor_position(splash_x: int, splash_w: int, text_y: float, text_h: float, cursor_h: int) -> tuple[int, float]:
    cursor_x = splash_x + splash_w // 2
    cursor_y = text_y + text_h - int(cursor_h * CURSOR_Y_OVERLAP_RATIO)
    return cursor_x, cursor_y


def make_scene(size: tuple[int, int], apps: list[tuple[str, str]], seed: int | None = None,
               stretch: bool = False, use_sides: bool = False) -> bios_shell.Scene:
    """A new set of banners every time, like every boot of the console."""
    if seed is None:
        seed = int.from_bytes(os.urandom(4), "little")
    return bios_shell.Scene(size, [name for name, _ in apps], PS1_FONT_SHEET, PS1_FONT_JSON, CURSOR_PATH, seed,
                            stretch, use_sides)


class MenuState:
    """What the menu shows, advanced one field at a time."""

    def __init__(self, count: int, visible: int = bios_shell.VISIBLE_ITEMS) -> None:
        self.count = count
        self.visible = visible
        self.selected = 0
        self.first = 0
        self.grown: int | None = None
        self.fade: int | None = None  # brightness of the confirmed text
        self._slide = 0
        self._slide_dir = 0

    def move(self, step: int) -> None:
        target = self.selected + step
        if self.fade is not None or not 0 <= target < self.count:
            return
        self.selected = target
        self.grown = None
        first = max(min(self.first, target), target - self.visible + 1)
        if first != self.first:
            self._slide, self._slide_dir = SLIDE_FIELDS, 1 if first > self.first else -1
        self.first = first

    def confirm(self) -> None:
        if self.fade is None and self.count:
            self.grown = self.selected
            self.fade = FADE_START

    @property
    def faded(self) -> bool:
        return self.fade is not None and self.fade < 0

    def tick(self) -> None:
        if self.fade is not None:
            self.fade -= FADE_STEP
        elif self.count:
            self.grown = self.selected
        self._slide = max(self._slide - 1, 0)

    @property
    def shift(self) -> float:
        return self._slide_dir * self._slide / SLIDE_FIELDS * bios_shell.ITEM_SPACING

    def view(self) -> dict:
        """Arguments for Scene.draw."""
        y = bios_shell.ITEM_Y + (self.selected - self.first) * bios_shell.ITEM_SPACING + self.shift
        text_h = 24 * bios_shell.SELECTED_SCALE
        cursor = None
        if self.count and self.fade is None:
            cursor = _cursor_position(bios_shell.ITEM_X - 108, 216, y - text_h / 2, text_h,
                                      bios_shell.CURSOR_SIZE[1])
        return dict(first=self.first, grown=self.grown, cursor=cursor, shift=self.shift,
                    dim=None if self.fade is None else (self.selected, max(self.fade, 0)))


def show_background(display: Display, scene: bios_shell.Scene) -> None:
    display.image(scene.background, (0, 0))
    display.present()


def _ignore_input() -> None:
    """Presses don't count while the items aren't up, but a controller plugged
    in meanwhile still has to be opened."""
    for event in pygame.event.get():
        controller.get_action(event)


def hold_background(display: Display, scene: bios_shell.Scene) -> None:
    """The background alone for as long as the shell shows it."""
    show_background(display, scene)
    end = time.perf_counter() + BACKGROUND_FIELDS / FIELDS_PER_SECOND
    while (left := end - time.perf_counter()) > 0:
        _ignore_input()
        time.sleep(min(left, 0.01))


def run(display: Display, apps: list[tuple[str, str]], scene: bios_shell.Scene | None = None) -> None:
    scene = scene or make_scene(display.size, apps)
    state = MenuState(len(apps), scene.visible)
    shelf: _Shelf | None = None
    clock = pygame.time.Clock()
    shown = None

    while True:
        for event in pygame.event.get():
            action = controller.get_action(event)
            if action in (Action.QUIT, Action.BACK):
                return
            if action == Action.UP:
                state.move(-1)
            elif action == Action.DOWN:
                state.move(1)
            elif action == Action.CONFIRM and state.fade is None:
                log.info("Selecionado: %s", apps[state.selected][0])
                state.confirm()

        if state.faded:
            hold_background(display, scene)
            if apps[state.selected][1] == GAMES:
                shelf = shelf or _Shelf(scene)
                display = shelf.open(display)
            else:
                display.close()
                display = _launch(*apps[state.selected])
            hold_background(display, scene)
            state.fade, state.grown, shown = None, None, None
            continue

        view = state.view()
        if view != shown:
            scene.draw(display, **view)
            display.present()
            shown = view
        state.tick()
        clock.tick(FIELDS_PER_SECOND)


class _Shelf:
    """The game library, as it was left the last time."""

    def __init__(self, scene: bios_shell.Scene) -> None:
        self._menu_scene = scene
        self._scene = LibraryScene(scene, PS1_FONT_SHEET, PS1_FONT_JSON, int.from_bytes(os.urandom(4), "little"))
        self._state = library.LibraryState()

    def open(self, display: Display) -> Display:
        """Shows it until the user goes back to the menu; every game returns here."""
        while True:
            self._state.update(games.load_systems(GAMES_INI))
            if not self._state.systems:
                return display
            game = library.choose(display, self._scene, self._state)
            hold_background(display, self._menu_scene)
            if game is None:
                return display
            display.close()
            display = _launch(self._state.current.log_tag, game.command)
            hold_background(display, self._menu_scene)


def _journal_tag(name: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", name.lower()).strip("-")


def _launch_argv(name: str, cmd: str) -> list[str]:
    # systemd-cat dá exec no comando: o returncode é o do app, e o stdout/stderr
    # vai pro journal com a tag do app (journalctl -t duckstation) em vez de python3.
    return ["systemd-cat", "-t", _journal_tag(name), "--", "sh", "-c", cmd]


def _reopen_display() -> Display:
    """An app that crashed may hold the screen for a moment after it is gone."""
    give_up = time.monotonic() + DISPLAY_TIMEOUT
    while True:
        try:
            return open_display((WIDTH, HEIGHT), pygame.FULLSCREEN if IS_PI else 0)
        except pygame.error as error:
            if time.monotonic() >= give_up:
                raise
            log.warning("Tela ainda ocupada: %s", error)
            pygame.display.quit()
            time.sleep(0.25)


def _launch(name: str, cmd: str) -> Display:
    quit_after = cmd.startswith("!")
    if quit_after:
        cmd = cmd[1:]

    log.info("Lançando: app=%s cmd=%s", name, cmd)
    pygame.display.quit()

    clean_env = {k: v for k, v in os.environ.items() if not k.startswith("SDL_")}
    argv = _launch_argv(name, cmd) if shutil.which("systemd-cat") else ["sh", "-c", cmd]
    t0 = time.monotonic()
    result = subprocess.run(argv, env=clean_env)
    elapsed = time.monotonic() - t0
    log.info("App encerrado: app=%s returncode=%d duração=%.1fs", name, result.returncode, elapsed)

    if quit_after:
        sys.exit(0)

    display = _reopen_display()
    pygame.event.clear()
    controller.reopen()
    return display
