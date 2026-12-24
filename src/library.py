"""The game library: goes through the systems and their games, and opens one.

The BIOS has its memory card screen for this; the way it behaves is the menu's
(src.menu): the cursor moves at once, no wrapping around, and what is chosen
fades to black before it opens. Covers show up one by one, like the saves do
while the shell reads a card.
"""

import logging

import pygame

from src import controller
from src.controller import Action
from src.display import Display
from src.games import Game, System
from src.library_shell import COLUMNS, ROWS, TABS, LibraryScene

log = logging.getLogger("ps1.library")

FIELDS_PER_SECOND = 60
FADE_FIELDS = 30
SLIDE_FIELDS = 7


class LibraryState:
    """What the library shows, advanced one field at a time."""

    def __init__(self) -> None:
        self.systems: list[System] = []
        self.system = 0
        self.first_tab = 0
        self.fade: int | None = None  # fields left for the chosen game to go dark
        self._places: dict[str, int] = {}  # game selected in each system
        self._first_rows: dict[str, int] = {}
        self._tab_slide = self._row_slide = 0  # signed fields left

    def update(self, systems: list[System]) -> None:
        """Takes a new list, staying on the same system and game if they are still there."""
        name, path = (self.current.name, self.game.path) if self.systems else (None, None)
        self.systems = systems
        self.system = next((i for i, s in enumerate(systems) if s.name == name), 0)
        for system in systems:
            self._places[system.name] = min(self._places.get(system.name, 0), len(system.games) - 1)
        for i, game in enumerate(self.current.games if systems else []):
            if game.path == path:
                self._places[self.current.name] = i
        self.fade, self._tab_slide, self._row_slide = None, 0, 0
        if systems:
            self._scroll_tabs()
            self._scroll_rows()
            self._tab_slide = self._row_slide = 0

    @property
    def current(self) -> System:
        return self.systems[self.system]

    @property
    def selected(self) -> int:
        return self._places[self.current.name]

    @property
    def first_row(self) -> int:
        return self._first_rows.get(self.current.name, 0)

    @property
    def game(self) -> Game:
        return self.current.games[self.selected]

    def move(self, step: int) -> None:
        """To another game: 1 or -1 along the row, COLUMNS or -COLUMNS to another row."""
        if self.fade is not None:
            return
        last = len(self.current.games) - 1
        target = self.selected + step
        if step == COLUMNS and target > last and self.selected // COLUMNS < last // COLUMNS:
            target = last  # the last row is shorter
        if 0 <= target <= last:
            self._places[self.current.name] = target
            self._scroll_rows()

    def change_system(self, step: int) -> None:
        if self.fade is None and 0 <= self.system + step < len(self.systems):
            self.system += step
            self._row_slide = 0
            self._scroll_tabs()

    def _scroll_tabs(self) -> None:
        first = max(min(self.first_tab, self.system), self.system - TABS + 1)
        if first != self.first_tab:
            self._tab_slide = SLIDE_FIELDS if first > self.first_tab else -SLIDE_FIELDS
        self.first_tab = first

    def _scroll_rows(self) -> None:
        row, before = self.selected // COLUMNS, self.first_row
        first = max(min(before, row), row - ROWS + 1)
        if first != before:
            self._row_slide = SLIDE_FIELDS if first > before else -SLIDE_FIELDS
        self._first_rows[self.current.name] = first

    def confirm(self) -> None:
        if self.fade is None:
            self.fade = FADE_FIELDS

    @property
    def faded(self) -> bool:
        return self.fade == 0

    def tick(self) -> None:
        if self.fade:
            self.fade -= 1
        self._tab_slide -= (self._tab_slide > 0) - (self._tab_slide < 0)
        self._row_slide -= (self._row_slide > 0) - (self._row_slide < 0)

    def view(self) -> dict:
        """Arguments for LibraryScene.draw."""
        return dict(system=self.system, selected=self.selected, first_tab=self.first_tab, first_row=self.first_row,
                    tab_shift=self._tab_slide / SLIDE_FIELDS, row_shift=self._row_slide / SLIDE_FIELDS,
                    level=255 if self.fade is None else 255 * self.fade // FADE_FIELDS)


_MOVES = {Action.LEFT: -1, Action.RIGHT: 1, Action.UP: -COLUMNS, Action.DOWN: COLUMNS}
_TABS = {Action.PREVIOUS: -1, Action.NEXT: 1}


def choose(display: Display, scene: LibraryScene, state: LibraryState) -> Game | None:
    """Runs the screen until a game is chosen; None goes back to the menu."""
    clock = pygame.time.Clock()
    shown = None
    while True:
        for event in pygame.event.get():
            action = controller.get_action(event, can_go_back=True)
            if action is Action.QUIT:
                pygame.event.post(pygame.event.Event(pygame.QUIT))  # for the menu too
                return None
            if action is Action.BACK and state.fade is None:
                return None
            if action in _MOVES:
                state.move(_MOVES[action])
            elif action in _TABS:
                state.change_system(_TABS[action])
            elif action is Action.CONFIRM and state.fade is None:
                log.info("Jogo escolhido: %s (%s)", state.game.title, state.current.name)
                state.confirm()
        if state.faded:
            return state.game

        waiting = _next_cover(scene, state)
        if waiting is not None:
            scene.load(waiting)
            shown = None
        view = state.view()
        if view != shown:
            scene.draw(display, state.systems, **view)
            display.present()
            shown = view
        state.tick()
        clock.tick(FIELDS_PER_SECOND)


def _next_cover(scene: LibraryScene, state: LibraryState) -> Game | None:
    """The next one to read: what is on screen, then the rest of the system, then the neighbors'."""
    start = state.first_row * COLUMNS
    games = state.current.games[start:] + state.current.games[:start]
    for i in (state.system + 1, state.system - 1):
        if 0 <= i < len(state.systems):
            games = games + state.systems[i].games
    return next((game for game in games if not scene.loaded(game)), None)
